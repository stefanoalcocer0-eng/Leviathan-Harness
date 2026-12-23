"""Opt-in source build. No changes to the packaged runtime or the model."""
import os, subprocess, sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
work=root/'state'/('llama-671-v8-'+str(int(os.environ.get('LEVIATHAN_READERS','8'))))
rev='123d31f7860916dead7eb13753be014a36ee9e43'
def call(*args):subprocess.check_call(args,cwd=work)
work.mkdir(exist_ok=True,parents=True)
if not (work/'.git').exists():
    call('git','init')
    call('git','remote','add','origin','https://github.com/ggml-org/llama.cpp.git')
    call('git','fetch','--depth','1','origin',rev)
    call('git','checkout','--detach',rev)
if subprocess.check_output(['git','rev-parse','HEAD'],cwd=work,text=True).strip()!=rev:sys.exit('Unexpected source revision')
def patch(name,edits):
    path=work/name if '/' in name else work/'src'/name
    src=subprocess.check_output(['git','show',rev+':'+path.relative_to(work).as_posix()],cwd=work).decode()
    new=src
    for old,repl in edits:
        if new.count(old)!=1:raise ValueError('Source mismatch '+old)
        new=new.replace(old,repl)
    if path.read_text(encoding='utf8') not in (src,new):sys.exit('Preserving local edits to '+name)
    if path.read_text(encoding="utf8")==new:return
    path.write_text(new,encoding='utf8')
patch('tools/server/server-context.cpp',[
    ('    std::vector<uint64_t> n_accepted_per_pos;', '    std::vector<uint64_t> n_accepted_per_pos, levi_offered;'),
    ('        n_accepted_per_pos.clear();','        n_accepted_per_pos.clear();\n        levi_offered.clear();'),
    ('            slot.stats.n_draft_verif_steps += 1;', '''            slot.stats.n_draft_verif_steps += 1;
            if (slot.levi_offered.size()<n_draft) slot.levi_offered.resize(n_draft,0);
            for (size_t i=0;i<n_draft;++i) ++slot.levi_offered[i];'''),
    ('#include <algorithm>','#include <algorithm>\n#include <cstdlib>'),
    ('        return n_draft_max;', '''        if (std::getenv("LEVIATHAN_ADAPT") && stats.n_draft_verif_steps >= 4) {
            // Probe the full width every eighth verification to allow recovery.
            if (stats.n_draft_verif_steps % 8 != 0) {
                int useful = 1;
                for (size_t i=0; i<n_accepted_per_pos.size(); ++i) {
                    if (i>=levi_offered.size() || (levi_offered[i]>=3 && double(n_accepted_per_pos[i])/levi_offered[i]<0.40)) break;
                    useful = int(i)+2;
                }
                n_draft_max = std::min(n_draft_max,useful);
            }
        }
        return n_draft_max;''')])
patch('llama-model.cpp',[
    ('ml.init_mappings(true,','ml.init_mappings(std::getenv("FORGE_COLD_MAP") == nullptr,'),
    ('#include "llama-model.h"','#include "llama-model.h"\n#include <cstdlib>')])
threads=int(os.environ.get('LEVIATHAN_READERS','8'))
if not 2<=threads<=16:raise ValueError('Use 2 to 16 SSD workers')
patch('llama-moe-cache.cpp',[
    ('#include <algorithm>', '#include <algorithm>\n#if defined(__linux__)\n#include <sys/mman.h>\n#endif'),
    ('static constexpr int32_t n_threads = 8;',f'static constexpr int32_t n_threads = {threads};'),
    ('    std::vector<int32_t> ids;', '    std::vector<int32_t> ids;\n'+(root/'experimental/lookahead.inc').read_text()),
    ('        // part of the misses is computed','        levi_forecast(il,n_tokens);\n        // part of the misses is computed'),
    ('        // the workers are idle between uploads','        levi_balance(decode);\n        // the workers are idle between uploads'),
    ('                pieces.push_back({ f->fd, start,', '''                if (levi_phase && !pieces.empty()) {
                    auto & last=pieces.back();
                    if (last.fd==f->fd && last.dst==r.dst && last.src+last.n==r.src+done &&
                        last.dst_offs+last.n==r.offs+done && last.skew+last.n+n<=slot_size) {
                        last.n+=n;
                        last.size=GGML_PAD(last.skew+last.n,f->align);
                        last.n_need=std::min(last.size,f->size-last.offs);
                        done+=n;
                        continue;
                    }
                }
                pieces.push_back({ f->fd, start,'''),
    ('#include "llama-moe-cache.h"','#include "llama-moe-cache.h"\n#include <memory>\n#include <new>'),
    ('    struct slot {\n        uint8_t', (root/'experimental/packed-cache.inc').read_text()+'\n    struct slot {\n        uint8_t'),
    ('        for (int32_t i = 0; i < n_threads; ++i) {','        forge_init();\n        for (int32_t i = 0; i < n_threads; ++i) {'),
    ('        // the backends may already be freed','        forge_report();\n        // the backends may already be freed'),
    ('const size_t  budget    = (size_t) ((double) size*d.split/split_sum*g.host_bytes/d.host_bytes);',
     'size_t budget = (size_t) ((double) size*d.split/split_sum*g.host_bytes/d.host_bytes);\n'+(root/'experimental/group-budget.inc').read_text()),
    ('    int32_t victim(int32_t il) const {',
     (root/'experimental/renewal.inc').read_text()+'\n    int32_t victim(int32_t il) const {'),
    ('            use(il, key);','            forge_observe(il, key, n_tokens);\n            use(il, key);'),
    ('            const int32_t s = victim(il);','            const int32_t s = forge_victim(il, n_tokens);'),
    ('    void worker() {',(root/'experimental/ready-first.inc').read_text()+'\n    void worker() {'),
    ('void upload(ggml_backend_t backend, const std::vector<range> & ranges) {',
     'void upload(ggml_backend_t backend, const std::vector<range> & ranges, bool decode = false) {'),
    ('        // keep up to n_slots reads in flight',
     '        if (decode && forge_wave(backend, st)) return;\n        // keep up to n_slots reads in flight'),
    ('            reader->upload(backend, uploads);',
     '            reader->upload(backend, uploads, n_tokens == 1);'),
    ('const bool res = read_piece(p);','const bool res = forge_read(p);')])
call('cmake','-S','.','-B','build','-DGGML_CUDA=ON','-DGGML_RPC=ON','-DGGML_CUDA_FORCE_MMQ='+('ON' if os.environ.get('LEVIATHAN_MMQ')=='1' else 'OFF'),'-DLLAMA_BUILD_TOOLS=ON','-DCMAKE_CUDA_ARCHITECTURES='+os.environ.get('FORGE_SM','86;89'),
     '-DCMAKE_BUILD_TYPE=Release','-DLLAMA_BUILD_TESTS=OFF','-DLLAMA_BUILD_EXAMPLES=OFF','-DLLAMA_BUILD_SERVER=ON',
     '-DLLAMA_BUILD_UI=OFF','-DLLAMA_CURL=OFF','-DGGML_NATIVE=ON')
call('cmake','--build','build','--config','Release','--target','llama-server','ggml-rpc-server','--parallel','2')
binary=next((work/'build/bin').rglob('llama-server.exe' if os.name=='nt' else 'llama-server'))
(root/'state/experimental-server.txt').write_text(str(binary),encoding='utf8')
print('Experimental server built. Select with start experimental deepseek')
