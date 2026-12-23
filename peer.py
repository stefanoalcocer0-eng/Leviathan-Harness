"""Two-PC experiments. All RPC endpoints are loopback only."""
import json, os, re, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ENDPOINT='127.0.0.1:50053'

def binary():
    return Path((ROOT/'state/experimental-server.txt').read_text().strip()).resolve(strict=True)

def worker():
    exe=binary().with_name('ggml-rpc-server'+('.exe' if os.name=='nt' else ''))
    return subprocess.call([str(exe),'--host','127.0.0.1','--port','50052','--device','CUDA0'],cwd=exe.parent)

def options(mode,env,settings):
    exe=binary()
    rpc=['--rpc',ENDPOINT]
    out=subprocess.check_output([str(exe),*rpc,'--list-devices'],env=env,cwd=exe.parent,
                                text=True,timeout=30)
    match=re.search(r'^\s*(RPC0(?:\[127\.0\.0\.1:50053\])?): .*?\(\d+ MiB, (\d+) MiB free\)',out,re.M)
    if not match or not re.search(r'^\s*CUDA0:',out,re.M):
        raise RuntimeError('Missing CUDA0 or tunneled RPC0. Check worker and SSH tunnel.')
    remote,free=match.groups()
    budget=int(free)-2048
    if budget<=0:raise MemoryError('Insufficient remote VRAM')
    if mode in ('layers','hybrid'):
        if not settings['cache']:raise MemoryError('Layer split needs expert cache')
        # Conservative starting fraction. Remote shared weights and KV also use VRAM.
        frac=min(.25,budget/(settings['cache']+24000))
        if frac<.04:raise MemoryError('Too little headroom for a second stage')
        # Keep the local share within the original placement. Reserve space
        # for shared blocks and scratch on the remote CUDA device.
        local=settings['cache']
        total=int(local/(1-frac))
        settings['peer_total_cache_mib']=total
        settings['peer_remote_fraction']=frac
        if mode=='hybrid':
            rpc+=['--moe-cache-cpu-share','0.25']
        return rpc+['--device','CUDA0,'+remote,'--split-mode','layer','--tensor-split',f'{1-frac},{frac}']
    path=Path(os.environ['LEVIATHAN_DRAFT']).expanduser().resolve(strict=True)
    if not path.is_file() or path.suffix.lower()!='.gguf' or path.stat().st_size>budget*1048576:
        raise ValueError('Use a single compatible GGUF draft fitting remote VRAM')
    return rpc+['--device','CUDA0','--spec-type','draft-simple','--spec-draft-device',remote,
                '--spec-draft-model',str(path),'--spec-draft-ngl','99','--spec-draft-n-max',
                str(min(4,settings['micro']-1)),'--spec-draft-n-min','1']

def index(files,goal,budget):
    import studio
    for value in files.values():
        studio.check(value)
    payload=json.dumps([files,goal,budget]).encode()
    if len(payload)>16000000:raise ValueError('Index snapshot too large')
    raw=subprocess.check_output(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes',
          'leviathan-worker','cd Leviathan && .venv/bin/python peer.py index'],
          input=payload,timeout=45)
    # Only accept a selection reproducible from local source.
    order=json.loads(raw)
    if not isinstance(order,list) or len(order)!=len(files) or set(order)!=set(files):
        raise ValueError('Invalid remote index')
    return order

if __name__=='__main__':
    if sys.argv[1:]==['worker']:sys.exit(worker())
    if sys.argv[1:]==['index']:
        import studio
        files,goal,budget=json.loads(sys.stdin.buffer.read(16000001))
        print(json.dumps(studio.rank_files(files,goal)[0]))
    else:sys.exit('Use worker or index')
