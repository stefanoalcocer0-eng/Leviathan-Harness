"""Local full-task selection for a single 671B checkpoint."""
import collections,hashlib,json,math,os,subprocess,time,zlib
import engine as e
import bench,deep,gpu671,studio
REPORT=e.STATE/'v8-tuning.json'

def inspect_weights():
    if not e.ready('deepseek'):raise ValueError('Download the model first')
    stats=collections.defaultdict(collections.Counter)
    for path in e.paths('deepseek'):
        with path.open('rb') as f:
            for name,dims,kind,size,offset in deep.directory(path,True):
                group=('expert' if '_exps' in name else 'attention' if 'attn' in name else 'other')+'-type-'+str(kind)
                row=stats[group]
                row['storage_bytes']+=size
                row['parameters']+=math.prod(dims)
                if row['samples']>=16:continue
                f.seek(offset)
                raw=f.read(min(262144,size))
                if not raw:raise EOFError(path)
                packed=zlib.compress(raw,1)
                started=time.perf_counter_ns()
                decoded=zlib.decompress(packed)
                row['reconstruction_ns']+=time.perf_counter_ns()-started
                if decoded!=raw:raise ValueError('Reconstruction failed')
                row.update(samples=1,raw=len(raw),compressed=len(packed))
    for row in stats.values():
        row['bpw_including_padding']=8*row['storage_bytes']/row['parameters']
        row['sample_ratio']=row['compressed']/row['raw']
    (e.STATE/'weight-samples.json').write_text(json.dumps(stats,indent=2))
    print(json.dumps(stats,indent=2))

def variants():
    threads=e.hardware()['threads']
    micro=e.cfg['deepseek']['microbatch']
    base=dict(threads=e.cfg['threads'],microbatch=micro,draft_tokens=0,kv='f16',
              cache_mib=e.cfg['deepseek']['cache_mib'])
    return [base,dict(base,threads=max(1,threads//2),microbatch=4),
            dict(base,microbatch=8,draft_tokens=2),dict(base,microbatch=16,draft_tokens=4),
            dict(base,microbatch=8,kv='q8_0'),dict(base,cache_mib=1024)]

def key():
    device=next(g for g in gpu671.cards() if g['uuid']==e.nvidia_uuid)
    values=['v9-map-k',device['uuid'],device['driver'],e.cfg,variants(),bench.fingerprint,
            e.catalog['deepseek']['revision'],str(e.MODELS),os.getenv('LEVIATHAN_REMOTE_TESTS'),
            os.getenv('LEVIATHAN_REMOTE_INDEX')]
    return hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()

def configure(spec):
    spec=spec.copy()
    e.cfg['threads']=spec.pop('threads')
    e.cfg['deepseek'].update(spec)

def apply():
    doc=json.loads(REPORT.read_text())
    if doc['key']!=key() or doc.get('winner') not in variants():
        raise ValueError('No matching successful tuning run')
    configure(doc['winner'])
    print('Selected from completed coding tasks',doc['winner'])

def counters():
    try:
        with e.request('/metrics',timeout=4) as response:
            lines=response.read(1048576).decode().splitlines()
        return {l.split()[0]:float(l.split()[1]) for l in lines
                if l.startswith('llamacpp:spec_decode_num_') and '{' not in l}
    except (OSError,ValueError,IndexError):return {}

def thermal():
    try:
        fields='temperature.gpu,clocks.current.sm,power.draw,clocks_event_reasons.hw_thermal_slowdown,clocks_event_reasons.sw_thermal_slowdown'
        return subprocess.check_output(['nvidia-smi','-i',e.nvidia_uuid,'--query-gpu='+fields,
             '--format=csv,noheader,nounits'],timeout=5,text=True,stderr=subprocess.DEVNULL).strip()
    except (OSError,subprocess.SubprocessError):return None

def save(doc):
    tmp=REPORT.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc,indent=2))
    tmp.replace(REPORT)

def tune():
    if e.cfg['server_path'] or e.cfg['deepseek']['trace']:raise ValueError('Use stock with tracing off')
    if studio.sandbox({},'python -V','python:3.12-alpine')[0]:raise ValueError('Check Docker')
    signature=key()
    doc=dict(key=signature,runs=[],winner=None)
    if REPORT.exists():
        previous=json.loads(REPORT.read_text())
        if previous['key']==signature:doc=previous
    original=json.loads(json.dumps(e.cfg))
    tasks=[next(t for t in bench.tasks if t['name']==name) for name in ('intervals','scheduler','repository')]
    for spec in variants():
        row=next((r for r in doc['runs'] if r['settings']==spec),None)
        if row and len(row['tasks'])==len(tasks):continue
        if not row:
            row=dict(settings=spec,tasks=[])
            doc['runs'].append(row)
        configure(spec)
        e.cfg['collect_metrics']=True
        doc['winner']=None
        print('Evaluating',spec,flush=True)
        try:
            start=time.monotonic()
            gpu671.launch(e,deep,'stream','coding evaluation')
            if e.active.get('retry'):raise RuntimeError('Changed placement after retry')
            actual=[e.active[k] for k in ('cache','layers','micro','threads','kv')]
            if actual!=row.get('actual',actual):row['tasks']=[]
            row.update(actual=actual,load_s=time.monotonic()-start)
            row.pop('error',None)
            for task in tasks[len(row['tasks']):]:
                before=thermal()
                begin=time.monotonic()
                result=bench.solve(task,print,0)
                result.update(seconds=time.monotonic()-begin,before=before,after=thermal())
                row['tasks'].append(result)
                row['speculation']=counters()
                save(doc)
                print(task['name'],result['passed'],round(result['seconds'],1),'seconds',flush=True)
        except Exception as exc:
            row['error']=str(exc)[:240]
            print(row['error'])
        finally:
            e.stop()
            e.cfg.clear()
            e.cfg.update(json.loads(json.dumps(original)))
            save(doc)
        if e.memory()[1]/e.G<original['reserve_ram_gib']+1:return
    complete=[r for r in doc['runs'] if len(r['tasks'])==len(tasks) and not r.get('error')]
    def score(r):
        return (sum(t['passed'] for t in r['tasks']),sum(t['first'] for t in r['tasks']),
                -sum(t['seconds'] for t in r['tasks']))
    best=max(complete,key=score,default=None)
    baseline=next((r for r in complete if r['settings']==variants()[0]),None)
    if baseline and best and score(best)[0]:doc['winner']=best['settings']
    save(doc)
    print('Local selection',doc['winner'])
