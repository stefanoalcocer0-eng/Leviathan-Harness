"""Independent helper servers, reachable only through loopback or user SSH forwards."""
import json
import os
import re
import signal
import socket
import subprocess
import time
import urllib.request
import urllib.error
import engine as e

PORTS = {'coder':17901, 'scout':17902, 'review':17903, 'qwen4':17904}
MIB = 1 << 20


def plan(mode, hw):
    """Budget model bytes plus per-process scratch. Runtime allocation may differ."""
    roles = {'small':['coder','scout','review'], 'large':['qwen4','scout']}[mode]
    ram = int((hw['free'] - e.reserve_ram()) * 1024)
    gpu = 0 if e.cfg['cpu_only'] else max(0, hw['available'] - e.cfg['reserve_vram_mib'])
    jobs = []
    for role in roles:
        name = 'helper-' + role
        optional = mode == 'large' and role == 'scout'
        if not e.ready(name):
            if optional:
                print('Optional scout missing. Running Qwen4 alone.')
                continue
            raise FileNotFoundError('Download the agent pack first. Missing ' + role)
        e.trusted(name)
        # The second pinned Qwen4 shard is the lazy per-layer embedding table.
        weight = (e.catalog[name]['files'][0]['size'] + MIB - 1) // MIB
        if role == 'qwen4':
            amount = min(gpu, weight + 1536) if gpu >= 3072 else 0
            host = max(0, weight - max(0,amount - 1536)) + 1536
        else:
            amount = weight + 768 if gpu >= weight + 768 else 0
            host = 448 if amount else weight + 640
        if host > ram:
            if optional:
                print('Insufficient headroom for scout alongside Qwen4.')
                continue
            raise MemoryError(f'Estimated {host} MiB host RAM needed for {role}, {ram} MiB left after reserves.')
        ram -= host
        gpu -= amount
        jobs.append((role, amount))
    return jobs


def launch(binary, role, amount, threads, key):
    env = {k:v for k,v in os.environ.items() if not k.startswith('LLAMA_ARG_')}
    env.pop('LEVIATHAN_AGENT_KEY',None)
    env.update(LLAMA_API_KEY=key, CUDA_MODULE_LOADING='LAZY',
               CUDA_VISIBLE_DEVICES=(e.nvidia_uuid or '0') if amount else '',
               GGML_CUDA_REGISTER_HOST='0')
    libroot = e.STATE/('cuda-b13359' if amount else 'cpu-b13359')
    paths = [] if e.cfg['server_path'] else sorted({str(p.parent) for p in
             libroot.rglob('*.dll' if os.name=='nt' else '*.so*')})
    var = 'PATH' if os.name=='nt' else 'LD_LIBRARY_PATH'
    env[var] = os.pathsep.join(filter(None,[str(binary.parent),*paths,env.get(var)]))
    args = [binary,'-m',e.paths('helper-'+role)[0],'--alias',role,'--offline',
            '--host','127.0.0.1','--port',PORTS[role],'--no-ui','--no-mmproj',
            '--load-mode','mmap','--cache-ram',0,'-np',1,'-c',2048,'-b',128,
            '-ub',64,'-t',threads,'-tb',threads,'--reasoning','off','--no-warmup']
    if amount:
        avail = e.gpu_info()[2]
        if avail < e.cfg['reserve_vram_mib'] + amount - 128:
            raise MemoryError('VRAM headroom changed before loading ' + role)
        args += ['--fit','on','--fit-target',max(e.cfg['reserve_vram_mib'],avail-amount)]
    else:
        args += ['--fit','off','-ngl',0]
    if role == 'qwen4':
        args += ['--lazy-mode','on','-ot','per_layer_token_embd=CPU','--no-repack']
    print('Starting',role,'on loopback',PORTS[role],f'GPU budget {amount} MiB',flush=True)
    with (e.STATE/f'helper-{role}.log').open('ab') as log:
        return subprocess.Popen(list(map(str,args)),env=env,cwd=binary.parent,stdout=log,
            stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0)


def stop(processes):
    for p in processes.values():
        if p.poll() is None:
            try:p.send_signal(signal.CTRL_BREAK_EVENT if os.name=='nt' else signal.SIGINT)
            except OSError:pass
    for p in processes.values():
        try:p.wait(timeout=6)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()


def run(mode):
    key = os.getenv('LEVIATHAN_AGENT_KEY','')
    if not re.fullmatch('[A-Za-z0-9_-]{32,256}',key):
        raise ValueError('Set LEVIATHAN_AGENT_KEY to a random 32–256 character URL-safe token.')
    if not e.cfg['cpu_only']:
        import gpu671
        try:e.nvidia_uuid = gpu671.select()['uuid']
        except RuntimeError:
            if e.gpu_info()[1]:raise
    hw = e.hardware()
    jobs = plan(mode,hw)
    threads = max(1,(hw['threads']-1)//len(jobs))
    for role,_ in jobs:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',PORTS[role]))
    binaries = {cuda:e.runtime(cuda) for cuda in {bool(amount) for _,amount in jobs}}
    processes = {}
    low = 0
    def guard():
        nonlocal low
        for role,p in processes.items():
            if p.poll() is not None:
                raise RuntimeError(f'{role} exited. Inspect state/helper-{role}.log')
        low = low+1 if e.memory()[1]/e.G < (max(1,e.reserve_ram()*.55) if e.memory()[0]/e.G>=e.SMALL else e.reserve_ram()*.5) else 0
        if low >= 3:
            raise MemoryError('Stopping helper pool for low system RAM.')
    def interrupted(*_):
        raise KeyboardInterrupt
    old = signal.signal(signal.SIGTERM,interrupted)
    try:
        # Stagger initialization so --fit sees earlier allocations. Each live
        # process accepts requests independently once the pool is ready.
        for role,amount in jobs:
            guard()
            processes[role]=launch(binaries[bool(amount)],role,amount,threads,key)
            url=f'http://127.0.0.1:{PORTS[role]}/v1/models'
            req=urllib.request.Request(url,headers={'Authorization':'Bearer '+key})
            deadline=time.monotonic()+900
            while time.monotonic()<deadline:
                guard()
                try:
                    with e.local.open(req,timeout=2) as response:
                        if any(item['id']==role for item in json.load(response)['data']):break
                except urllib.error.HTTPError as exc:
                    if exc.code!=503:raise
                except OSError:pass
                time.sleep(1)
            else:raise TimeoutError('Timed out starting '+role)
        print('Helpers ready:',', '.join(processes),'| Ctrl+C stops all',flush=True)
        while not e.cancel.wait(1):guard()
    except KeyboardInterrupt:
        print('Stopping helper pool.')
    finally:
        signal.signal(signal.SIGTERM,old)
        stop(processes)
