import http.client, signal, atexit, hashlib, json, os, platform, secrets, shutil, socket, subprocess, tarfile, threading, time, zipfile
from pathlib import Path
import urllib.request as web
import psutil
import safeio
import streaming

ROOT=Path(__file__).resolve().parent
STATE=ROOT/'state'
MODELS=Path(os.environ.get('FORGE_MODELS',STATE/'models')).expanduser().resolve()
MODELS.mkdir(exist_ok=True,parents=True)
STATE.mkdir(exist_ok=True)
G=1024**3
cfg=json.loads((ROOT/'config.json').read_text())
status='Idle'
proc=None
active={}
cancel=threading.Event()
lock=threading.Lock()
api='http://127.0.0.1:17842'
key=secrets.token_urlsafe(32)
local=web.build_opener(web.ProxyHandler({}))

def memory():
    ram=psutil.virtual_memory()
    total,free=ram.total,ram.available
    try:
        cg=Path('/sys/fs/cgroup')
        limit=int((cg/'memory.max').read_text())
        total=min(limit,total)
        stats=dict(x.split() for x in (cg/'memory.stat').read_text().splitlines())
        free=min(free,limit-int((cg/'memory.current').read_text())+int(stats.get('inactive_file',0)))
    except (OSError,ValueError): pass
    return total,free

SMALL=12 # GiB. Below this the fixed desktop reserve would leave no room for any model.
def reserve_ram(total=None):
    """GiB kept free. Machines with 12 GiB or more use config.json unchanged."""
    total=memory()[0]/G if total is None else total
    return cfg['reserve_ram_gib'] if total>=SMALL else min(cfg['reserve_ram_gib'],max(.35,.1*total))

def footprint(name,ctx):
    """Estimated GiB while loaded: weights, KV at f16 and scratch. An estimate, not a measurement."""
    row=catalog[name]
    kv=row.get('kv')
    return row['size']/G+(kv*ctx/1024**2+.35 if kv else 1.25)

_gpu_lock=threading.Lock()
_gpu_sample=None
nvidia_uuid=None
def hardware():
    global _gpu_sample
    total,free=memory()
    cg=Path('/sys/fs/cgroup')
    threads=psutil.cpu_count(logical=False) or os.cpu_count() or 1
    try:
        quota,period=(cg/'cpu.max').read_text().split()
        threads=min(threads,max(1,int(quota)//int(period)))
    except (OSError,ValueError): pass
    with _gpu_lock:
        if _gpu_sample is None or time.monotonic()-_gpu_sample[0]>2:
            _gpu_sample=(time.monotonic(),gpu_info())
        gpu,vram,avail,util=_gpu_sample[1]
    return dict(ram=round(total/G,2),free=round(free/G,2),gpu=gpu,vram=vram,available=avail,util=util,
                disk=round(shutil.disk_usage(MODELS).free/G,2),threads=threads,cpu=platform.processor() or platform.machine(),load=psutil.cpu_percent())

def gpu_info():
    if nvidia_uuid:
        import gpu671
        try:
            d=next(d for d in gpu671.cards() if d['uuid']==nvidia_uuid)
            return d['name'],d['total'],d['free'],d['utilization']
        except (StopIteration,OSError,subprocess.SubprocessError):
            return 'GPU telemetry unavailable',0,0,None
    gpu='CPU only'
    vram=avail=util=0
    try:
        line=subprocess.check_output(['nvidia-smi','--query-gpu=name,memory.total,memory.free,utilization.gpu','--format=csv,noheader,nounits'],timeout=4,text=True,stderr=subprocess.DEVNULL).splitlines()[0]
        gpu,a,b,c=line.split(', ')
        vram,avail=int(a),int(b)
        util=int(c) if c.isdigit() else None
    except (OSError,subprocess.SubprocessError,ValueError,IndexError): pass
    return gpu,vram,avail,util

catalog={}
def add(name,row,params,files):
    catalog[name]=dict(repo=row['repo'],revision=row['sha'],license=row['license'],params=params,files=files,
                       size=sum(f['size'] for f in files))
ds=json.loads((ROOT/'deepseek.json').read_text())
add('deepseek',ds,671,ds['files'])
for row in json.loads((ROOT/'research/survey.json').read_text()):
    for f in row['files']:
        base=f['rfilename'].lower()
        if '/' in base:continue
        for prefix,n,short in [('qwen2.5-coder-'+str(s)+'b-',s,'coder'+str(s)) for s in (.5,1.5,3,7,14,32)]+[
            ('qwen3-coder-30b-',30.53,'moe30'),('devstral-small-',23.57,'dev24'),('qwen3.5-9b-',9,'qwen9'),
            ('gpt-oss-20b-',20.91,'oss20'),('qwen3-coder-next-',79.67,'next80')]:
            if base.startswith(prefix):
                add(short+'-'+base.split('-')[-1][:-5],row,n,[f])

for compact_name,entry in json.loads((ROOT/'compact.json').read_text()).items():
    add(compact_name,entry,entry['params'],entry['files'])
    # Trial entries have not been run with the pinned runtime, so they are never chosen automatically.
    catalog[compact_name].update(kv=entry['kv_kib_per_token'],trial=entry['trial'],tuned=entry.get('tuned'))
# KiB of f16 KV per token, from each model's published config.json (layers x KV heads x head size x 4 bytes).
for coder_size,kib in (('0.5',12),('1.5',28),('3',36),('7',56),('14',192),('32',256)):
    for key in catalog:
        if key.startswith('coder'+coder_size+'-'):catalog[key]['kv']=kib
for helper_name,entry in json.loads((ROOT/'helpers.json').read_text()).items():
    add('helper-'+helper_name,entry,entry['params'],entry['files'])

def paths(name):
    return [MODELS/Path(f['rfilename']).name for f in catalog[name]['files']]

def ready(name):
    return all(p.is_file() and p.stat().st_size==f['size'] for p,f in zip(paths(name),catalog[name]['files']))

# MiB beside the weights: scratch buffers and the draft head's own context, then room for the desktop. Estimates.
SCRATCH,SPARE=700,512
def window(name,vram):
    """Largest context that keeps a tuned model wholly on the graphics card, or 0."""
    room=vram-SPARE-SCRATCH-catalog[name]['size']/1024**2
    # 8-bit KV takes a little over half of the f16 figure.
    return next((c for c in (32768,16384,8192) if catalog[name]['kv']*.55*c/1024<=room),0)

def tuned(h):
    """The two Qwen 27B models that come with Leviathan, for NVIDIA cards with about 12 GB or more."""
    if cfg['cpu_only'] or not cfg.get('qwen27',True) or h['vram']<11500 or h['ram']<SMALL:return []
    return [k for k,v in catalog.items() if v.get('tuned')]

THINK=('Intelligence','Extreme') # Styles where the tuned models reason before they answer.
def select(mode='Balanced',installed=False):
    h=hardware()
    if installed and mode!='Low memory':
        pair=[k for k in tuned(h) if ready(k) and window(k,h['available'])]
        pair.sort(key=lambda k:(catalog[k]['tuned']=='sharp')!=(mode in THINK))
        if pair:return pair[0]
    gpu=0 if cfg['cpu_only'] else max(0,h['available']-cfg['reserve_vram_mib'])/1024
    small=h['ram']<SMALL
    budget=max(0,h['free']-reserve_ram(h['ram'])-(0 if small else 1.25))+gpu
    if mode=='Low memory':budget*=.55
    def fits(k):return footprint(k,2048)<budget if small else catalog[k]['size']/G<budget*.93
    options=[k for k,v in catalog.items() if k!='deepseek' and not k.startswith('helper-') and not (v.get('trial') and not installed) and fits(k)
             and (ready(k) if installed else v['size']/G+3<h['disk'] or ready(k))
             and ('iq2' not in k or mode=='Extreme') and (installed or v['license']=='apache-2.0')]
    if not options:raise RuntimeError('No safe candidate found. Close other apps or install a smaller model.')
    def rank(k):
        p=catalog[k]['params']
        return (p if mode=='Extreme' else -abs(p-3) if mode=='Fast' else min(30.53,p)*(.75 if 'q3' in k else 1),
                'q4' in k,'q5' in k)
    return max(options,key=rank)

def message(s):
    global status
    status=s
    print(s,flush=True)

digest=safeio.digest
RECEIPTS=STATE/'verified.json'

def receipt(p,sha):
    """Remember which bytes were hashed, so launch can notice later changes cheaply."""
    with safeio.lock(STATE/'receipts.lock',wait=30):
        rows=safeio.load_json(RECEIPTS,{})
        st=p.stat()
        rows[str(p)]=dict(size=st.st_size,mtime_ns=st.st_mtime_ns,sha256=sha)
        safeio.save_json(RECEIPTS,rows)

def trusted(name):
    """Raise if a verified file changed. Files from older installs have no receipt and still load."""
    rows=safeio.load_json(RECEIPTS,{})
    for p,f in zip(paths(name),catalog[name]['files']):
        row=rows.get(str(p))
        if not row:
            message(f'{p.name} has no verification receipt. Run: start verify {name}')
            continue
        st=p.stat()
        if (row['size'],row['mtime_ns'],row['sha256'])!=(st.st_size,st.st_mtime_ns,f['lfs']['sha256']):
            raise ValueError(f'{p.name} changed after verification. Run: start verify {name}')

def verify(name):
    """Rehash from disk. Never modifies or removes a model file."""
    bad=[]
    for p,f in zip(paths(name),catalog[name]['files']):
        if not p.is_file():bad.append(p.name+' missing')
        elif p.stat().st_size!=f['size'] or digest(p)!=f['lfs']['sha256']:bad.append(p.name+' differs from the pinned checksum')
        else:receipt(p,f['lfs']['sha256'])
    message(name+(' verified' if not bad else ' FAILED · '+', '.join(bad)))
    return not bad

def fetch(url,p,size,sha):
    # Two writers on one partial file can pass a stream hash yet leave a hole on disk.
    with safeio.lock(p.with_name(p.name+'.lock'),label='Another download of '+p.name):
        return _fetch(url,p,size,sha)

def _fetch(url,p,size,sha):
    tmp=p.with_name(p.name+'.part')
    if p.exists():
        message('Checking '+p.name)
        if p.stat().st_size==size and digest(p)==sha:return receipt(p,sha)
        raise ValueError('Existing file differs. Move it aside first: '+str(p))
    # Hash while streaming. Seed only the already-downloaded prefix on resume.
    checker=hashlib.sha256()
    hashed=0
    for attempt in range(5):
        off=tmp.stat().st_size if tmp.exists() else 0
        if off>size:
            # Older releases let two installers append to one partial file.
            tmp.rename(tmp.with_suffix('.bad-'+secrets.token_hex(4)))
            message('Oversize partial file quarantined. Restarting '+p.name)
            off=0
        if off!=hashed:
            checker=hashlib.sha256()
            with tmp.open('rb') as prior:
                while chunk:=prior.read(4*1024**2):
                    if cancel.is_set():raise InterruptedError('Stopped')
                    checker.update(chunk)
            hashed=off
        if off==size:break
        if shutil.disk_usage(p.parent).free < size-off+2*G:raise OSError('Insufficient free space')
        try:
            req=web.Request(url,headers={'Range':f'bytes={off}-','User-Agent':'Forge-local/1'})
            with web.urlopen(req,timeout=90) as src:
                if src.status==206 and not src.headers.get('Content-Range','').startswith(f'bytes {off}-'):
                    raise ValueError('Unexpected byte range')
                if src.status==200 and off:
                    # Do not silently discard a multi-hour transfer.
                    raise ValueError('Server ignored Range. Partial preserved. Retry later or move aside '+str(tmp))
                if src.status not in (200,206):raise ValueError('Unexpected HTTP status')
                last=0
                with tmp.open('ab' if off else 'wb') as out:
                    while block:=src.read(4*1024**2):
                        if cancel.is_set():raise InterruptedError('Stopped. Run the same download to resume.')
                        if out.tell()+len(block)>size:raise ValueError('File exceeds pinned size')
                        out.write(block)
                        checker.update(block)
                        hashed+=len(block)
                        if time.monotonic()-last>3:
                            message(f'{p.name}  {100*out.tell()/size:.1f}%')
                            last=time.monotonic()
                    out.flush()
                    os.fsync(out.fileno())
            if tmp.stat().st_size==size:break
        except InterruptedError:raise
        except (OSError,http.client.IncompleteRead):
            if attempt==4:raise
            time.sleep(2**attempt)
    if tmp.stat().st_size<size:raise OSError('Transfer incomplete. Rerun to resume.')
    message('Verifying SHA-256 '+p.name)
    if hashed!=size or checker.hexdigest()!=sha:
        tmp.rename(tmp.with_suffix('.bad-'+secrets.token_hex(4)))
        raise ValueError('Bad checksum. File quarantined. Retry.')
    safeio.replace(tmp,p)
    receipt(p,sha)

def download(name):
    row=catalog[name]
    need=sum(max(0,f['size']-sum(q.stat().st_size for q in (p,p.with_name(p.name+'.part')) if q.exists()))
             for p,f in zip(paths(name),row['files']))
    reserve=(12 if name=='deepseek' else 3)*G
    message(f"{row['repo']} · {row['license']} · {need/G:.2f} GiB remaining on {MODELS}")
    if need and shutil.disk_usage(MODELS).free<need+reserve:raise OSError(f'Need {(need+reserve)/G:.1f} GiB free including reserve')
    for f,p in zip(row['files'],paths(name)):
        fetch(f"https://huggingface.co/{row['repo']}/resolve/{row['revision']}/{f['rfilename']}",p,f['size'],f['lfs']['sha256'])
    message(name+' verified')

def runtime(cuda):
    if cfg['server_path']:return Path(cfg['server_path']).resolve()
    win=os.name=='nt'
    folder=STATE/('cuda-b13359' if cuda else 'cpu-b13359')
    exe='llama-server'+('.exe' if win else '')
    found=runtime_ready(folder,exe)
    if found:return found
    with safeio.lock(STATE/'runtime.lock',wait=5):
        return runtime_ready(folder,exe) or install_runtime(folder,exe,cuda,win)

def runtime_ready(folder,exe):
    mark=folder/'complete'
    if not mark.exists():return None
    try:rows=json.loads(mark.read_text() or '{}') # v8 wrote an empty marker.
    except ValueError:return None
    if any(not (folder/n).is_file() or (folder/n).stat().st_size!=size for n,size in rows.items()):return None
    return next(folder.rglob(exe),None)

def install_runtime(folder,exe,cuda,win):
    assets=json.loads((ROOT/'runtime.json').read_text())
    suffix=('win-cuda-12.4-x64.zip' if cuda else 'win-cpu-x64.zip') if win else ('ubuntu-cuda-12.8-x64.tar.gz' if cuda else 'ubuntu-x64.tar.gz')
    selected=[k for k in assets if k.endswith(suffix)]
    if len(selected)!=(2 if cuda else 1):raise ValueError('Missing release metadata')
    if shutil.disk_usage(STATE).free<sum(assets[k][1] for k in selected)*3+G:raise OSError('Make space for runtime')
    # Unpack beside the live folder and swap only when it is whole.
    fresh=STATE/(folder.name+'.new')
    shutil.rmtree(fresh,ignore_errors=True)
    fresh.mkdir()
    for k in selected:
        url,size,sha=assets[k]
        p=STATE/k
        fetch(url,p,size,sha.split(':')[1])
        if win:
            with zipfile.ZipFile(p) as z:z.extractall(fresh)
        else:
            with tarfile.open(p) as z:z.extractall(fresh,filter='data')
    if not next(fresh.rglob(exe),None):raise RuntimeError('Runtime archive has no '+exe)
    rows={}
    for f in sorted(fresh.rglob('*')):
        if f.is_file():
            if not f.is_symlink():safeio.sync_file(f)
            rows[f.relative_to(fresh).as_posix()]=f.stat().st_size
    safeio.save_json(fresh/'complete',rows)
    if folder.exists():
        # Keep one damaged or older copy for inspection.
        old=STATE/(folder.name+'.previous')
        shutil.rmtree(old,ignore_errors=True)
        safeio.replace(folder,old)
    safeio.replace(fresh,folder)
    return next(folder.rglob(exe))

def settings(name,mode):
    h=hardware()
    if name=='deepseek':
        import deep
        return deep.plan(h,mode if mode in ('cpu','mapped','reference') else 'stream')
    cuda=not cfg['cpu_only'] and h['available']>cfg['reserve_vram_mib']+768
    ctx=2048 if mode=='Low memory' else cfg['context']
    small=h['ram']<SMALL
    if small and not cuda:
        # Keep the largest window that fits, rather than refusing to load.
        room=h['free']-reserve_ram(h['ram'])
        while ctx>2048 and footprint(name,ctx)>room:ctx//=2
    if cuda and catalog[name].get('tuned'):
        # Whole model on the card, bigger prompt batches, and the draft head stored inside the file.
        # Every drafted token is checked by the full model. The saved states live in system RAM.
        return dict(name=name,ctx=window(name,h['available']) or 8192,threads=cfg['threads'] or max(1,h['threads']-1 if h['threads']>4 else h['threads']),
                    batch=2048,micro=512,kv='q8_0',flash='on',layers='auto',cache=0,temp=.7,reserve=SPARE,tools=True,think=mode in THINK,
                    extra=['--no-mmproj','--spec-type','draft-mtp','--spec-draft-n-max',3,'--ctx-checkpoints',8])
    return dict(name=name,ctx=ctx,threads=cfg['threads'] or max(1,h['threads']-1 if h['threads']>4 else h['threads']),
                batch=256,micro=128,kv='q8_0',
                flash='on',layers='auto' if cuda else 0,cache=0,temp=cfg['temperature'],
                extra=['--ctx-checkpoints',2] if small else [])

def stop():
    global proc,_gpu_sample
    p=proc
    if p and p.poll() is None:
        try:
            p.send_signal(signal.CTRL_BREAK_EVENT if os.name=='nt' else signal.SIGINT)
            p.wait(timeout=10)
        except (OSError,subprocess.TimeoutExpired):
            if p.poll() is None:p.kill()
            p.wait()
    if p:_gpu_sample=None # The next model must see the memory this one gave back.
    if proc is p:proc=None

atexit.register(stop)

def request(route,data=None,timeout=10):
    return local.open(web.Request(api+route,data=json.dumps(data).encode() if data is not None else None,
        headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'}),timeout=timeout)

def monitor(p):
    low=0
    while p.poll() is None:
        total,free=memory()
        floor=max(1,cfg['reserve_ram_gib']*.5) if total/G>=SMALL else reserve_ram(total/G)*.5
        low=low+1 if free<floor*G else 0
        if low>=3:
            message('Stopped for low available RAM')
            p.terminate()
            return
        time.sleep(1)

def start(s):
    global active,proc
    if proc and proc.poll() is None and active==s:return
    stop()
    name=s['name']
    if not ready(name):raise ValueError('Download '+name+' first')
    trusted(name)
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',17842))==0:
            raise RuntimeError('Port 17842 is in use, probably by a llama-server left over from a crash. Close it and retry.')
    cuda=s['layers']!=0
    h=hardware()
    small=h['ram']<SMALL
    keep=reserve_ram(h['ram'])
    if h['free']<keep+1:raise MemoryError('Close other apps before loading')
    need=footprint(name,s['ctx']) if small else catalog[name]['size']/G+1
    if name!='deepseek' and need > h['free']-keep+(
        max(0,h['available']-s.get('reserve',cfg['reserve_vram_mib'])-s['cache'])/1024 if cuda else 0):
        raise MemoryError('Model exceeds reserved budget')
    binary=runtime(cuda)
    # Inherited LLAMA_ARG_* values could silently switch on server tools or remote binding.
    env={k:v for k,v in os.environ.items() if not k.startswith('LLAMA_ARG_')}
    env.pop('LEVIATHAN_AGENT_KEY',None)
    libroot=STATE/('cuda-b13359' if cuda else 'cpu-b13359')
    libs='' if cfg['server_path'] else os.pathsep.join(sorted({str(p.parent) for p in libroot.rglob('*.so*' if os.name!='nt' else '*.dll')}))
    var='PATH' if os.name=='nt' else 'LD_LIBRARY_PATH'
    env[var]=os.pathsep.join(filter(None,(str(binary.parent),libs,env.get(var))))
    env['CUDA_VISIBLE_DEVICES']=(nvidia_uuid or '0') if cuda else ''
    if cuda and s.get('nvidia'):
        env['CUDA_MODULE_LOADING']='LAZY'
    env['LLAMA_API_KEY']=key
    args=[binary,'-m',paths(name)[0],'--host','127.0.0.1','--port','17842','--offline','--no-ui','-np',1,
          '--load-mode','mmap','--cache-ram',0,'-c',s['ctx'],'-t',s['threads'],'-b',s['batch'],'-ub',s['micro'],
          '-ctk',s['kv'],'-ctv',s['kv'],'-fa',s['flash'],'-ngl',s['layers'],'--alias','forge']
    if cuda and name!='deepseek':args+=['--fit','on','--fit-target',s.get('reserve',cfg['reserve_vram_mib'])+s['cache']]
    if name=='deepseek' or s['cache']:args+=['--cpu-moe','--no-repack']
    if s['cache']:args+=['--moe-cache-mib',s['cache']]
    if name=='deepseek':
        args+=['-lv',4,'--no-mmproj']
        import deep
        deep.configure(s,args,env)
    args+=s.get('extra',[])
    message('Loading '+name)
    if cancel.is_set():raise InterruptedError('Stopped')
    with (STATE/'engine.log').open('ab') as log:
        proc=subprocess.Popen(list(map(str,args)),env=env,stdout=log,stderr=log,cwd=binary.parent,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=="nt" else 0)
    p=proc
    threading.Thread(target=monitor,args=(p,),daemon=True).start()
    begin=time.monotonic()
    try:
        while p.poll() is None and time.monotonic()-begin<1800:
            if cancel.is_set():raise InterruptedError('Stopped')
            try:
                with request('/v1/models',timeout=2) as r:
                    if json.load(r).get('data'):
                        active=s.copy()
                        if name=='deepseek':active['session']=time.time_ns()
                        message('Ready · '+name)
                        return
            except OSError:pass
            time.sleep(.7)
        raise RuntimeError('Load failed. Inspect state/engine.log. Try CPU only or a smaller model.')
    except BaseException:
        stop()
        raise

def sampling(s,agent=False):
    """Settings from the Qwen3.8 model card. Its presence penalty is left out for agents, because code repeats names."""
    row=dict(temperature=1.,top_p=.95,top_k=20,min_p=0) if s['think'] else dict(temperature=.7,top_p=.8,top_k=20,min_p=0)
    if not s['think'] and not agent:row['presence_penalty']=1.5
    return dict(row,chat_template_kwargs=dict(enable_thinking=s['think']))

def generate(messages,emit,limit=None,seed=42,sections=None,tools=None,calls=None):
    """Stream one reply. With tools, requested calls are added to the list `calls`; nothing is run here."""
    if active.get('provider'):
        import providers
        return providers.generate(messages,emit,limit,seed)
    begin=time.monotonic()
    answer=''
    metrics={}
    body=dict(model='forge',messages=messages,temperature=active['temp'],seed=seed,stream=True,
              stream_options={'include_usage':True},max_tokens=limit or min(cfg['max_tokens'],active['ctx']//2))
    if active.get('tools'):
        body.update(sampling(active,bool(tools)))
        if active['think']:body['max_tokens']=max(body['max_tokens'],active['ctx']//4)
    if tools:body['tools']=tools
    partial={}
    large=active['name']=='deepseek'
    if large:
        import deep
        tokens,body['max_tokens']=deep.fit_prompt(messages,body['max_tokens'],sections)
        body.update(cache_prompt=True,return_progress=True,timings_per_token=True)
        emit('log',f'671B · {tokens} prompt tokens · up to {body["max_tokens"]} generated')
        ps=psutil.Process(proc.pid)
        try:io=ps.io_counters()
        except (psutil.Error,AttributeError):io=None
        sample_at=0
    from contextlib import nullcontext
    activity=nullcontext()
    if large and active.get('nvidia'):
        import gpu671,sys
        activity=gpu671.Activity(sys.modules[__name__])
    complete=False
    with activity, streaming.completion(body,key,cancel) as r:
        for line in r:
            if cancel.is_set():raise InterruptedError('Stopped')
            if not line.startswith(b'data: '):continue
            if line.strip()==b'data: [DONE]':
                complete=True
                break
            item=json.loads(line[6:])
            if 'error' in item:raise RuntimeError(str(item['error']))
            if large and time.monotonic()>sample_at:
                sample_at=time.monotonic()+4
                h=hardware()
                metrics['peak_vram_mib']=max(metrics.get('peak_vram_mib',0),h['vram']-h['available'])
                metrics['peak_rss']=max(metrics.get('peak_rss',0),ps.memory_info().rss)
                progress=item.get('prompt_progress')
                if progress:emit('log',f"Prefill {progress['processed']} / {progress['total']} · cached {progress['cache']}")
                elif item.get('timings'):emit('log',f"Decoding · {item['timings'].get('predicted_n',0)} tokens")
            if item.get('usage'):metrics.update(item['usage'])
            if item.get('timings'):metrics.update(item['timings'])
            for choice in item.get('choices',[]):
                d=choice.get('delta',{})
                if d.get('content') or d.get('reasoning_content'):metrics.setdefault('ttft',time.monotonic()-begin)
                if d.get('content'):
                    answer+=d['content']
                    emit('text',d['content'])
                for c in d.get('tool_calls') or []:
                    row=partial.setdefault(c.get('index',0),dict(id='',name='',arguments=''))
                    row['id']=c.get('id') or row['id']
                    for k in ('name','arguments'):row[k]+=(c.get('function') or {}).get(k) or ''
    if not complete:raise RuntimeError('Incomplete generation. No partial edit applied.')
    metrics['elapsed']=time.monotonic()-begin
    if large:
        if io:
            try:
                final=ps.io_counters()
                metrics.update(read_bytes=final.read_bytes-io.read_bytes,write_bytes=final.write_bytes-io.write_bytes)
            except psutil.Error:pass
        if hasattr(activity,'result'):
            metrics.update(activity.result)
            generated=metrics.get('completion_tokens') or metrics.get('predicted_n')
            if generated and 'host_read_bytes' in metrics:
                metrics['host_read_mb_per_generated_token']=round(metrics['host_read_bytes']/generated/1e6,2)
        metrics['has_answer']=bool(answer)
        deep.record(metrics)
        warning=deep.draft_warning(metrics)
        if warning:emit('log',warning)
    emit('metrics',metrics)
    if calls is not None:calls+=[partial[i] for i in sorted(partial)]
    if not answer and not partial:raise ValueError('No final answer. Increase token budget or context.')
    return answer,metrics
