import engine as e, studio as st
import json, time, hashlib, statistics, sqlite3, threading, re, psutil
from suite.oracles import checks

tasks=json.loads((e.ROOT/'suite/tasks.json').read_text())
fingerprint=hashlib.sha256(json.dumps([tasks,checks],sort_keys=True).encode()).hexdigest()
def db():
    c=sqlite3.connect(e.STATE/'runs.db')
    c.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, data TEXT)')
    return c
def rows():
    with db() as c:return [json.loads(x[0]) for x in c.execute('select data from runs order by rowid desc')]
def record(key,r):
    with db() as c:c.execute('INSERT OR REPLACE INTO runs VALUES(?,?)',(key,json.dumps(r)))

def grade(files,task,stage):
    script='from solution import *\n'+checks[task]
    if task=='sequence' and stage:script+="x.undo()\nassert x.get('a')==2\n"
    if task=='sequence' and stage==2:script+="s=x.snapshot()\ns['a']=7\nassert x.get('a')==2\n"
    import secrets
    nonce=secrets.token_hex(16)
    code,out=st.sandbox({**files,'grader.py':script+f'\nprint("{nonce}")\n'},'python grader.py','python:3.12-alpine',30)
    return code==0 and out.strip().endswith(nonce)

def solve(t,emit,rep):
    name=t['name']
    files=t.get('files',{}).copy()
    metrics=[]
    results=[]
    if name=='repository':
        files.update({f'lib/m{i}.py':f'def item{i}(): return {i}\n' for i in range(1500)})
    for stage,task in enumerate([t['task']]+t.get('follow',[])):
        feedback=''
        for attempt in range(2):
            src=st.retrieve(files,task+' solution.py pricing report policy',e.active['ctx'])
            prompt='Write Python 3.12 standard library code. Return ONLY a JSON object mapping filenames to complete source strings. Entry file solution.py. No placeholders. '+task+'\n'+src+feedback
            try:
                raw,m=e.generate([dict(role='user',content=prompt)],lambda *_:None,seed=42+rep+attempt)
            except ValueError as err:
                if not str(err).startswith('No final answer.'):raise
                metrics.append(dict(no_answer=True))
                feedback='\nOutput a concise complete solution. Previous reply was empty.'
                ok=False
                continue
            metrics.append(m)
            try:
                edits=json.loads(re.sub(r'^```(?:json)?\s*|\s*```$','',raw.strip()))
                if not isinstance(edits,dict) or not edits or len(edits)>12:raise ValueError()
                for k,v in edits.items():
                    st.path(st.projects/'scratch',k)
                    st.check(v)
                    if not k.endswith('.py') or re.search(r'(?m)^\s*(?:pass|[.]{3})\s*$|NotImplementedError|unittest.skip|grader.py',v):raise ValueError()
                files.update(edits)
                ok=grade(files,name,stage)
            except (TypeError,ValueError,TimeoutError):ok=False
            if ok:break
            feedback='\nChecks failed. Review edge cases and interface. Return corrected complete file JSON only.'
        results.append(dict(first=ok and attempt==0,passed=ok))
        if not ok:break
    return dict(task=name,first=all(x['first'] for x in results),passed=all(x['passed'] for x in results),steps=results,metrics=metrics)

def variants(k):
    base=e.settings(k,'Balanced')
    yield base
    yield dict(base,ctx=2048,batch=128,micro=64,kv='f16',flash='auto',temp=0)
    yield dict(base,ctx=8192,threads=max(1,base['threads']-1),batch=128,micro=32)
    if base['layers']:
        yield dict(base,layers=12,threads=max(1,base['threads']//2))
        if k.startswith(('moe','oss','next')):yield dict(base,cache=768)

def sample(done,r):
    while not done.is_set():
        h=e.hardware()
        r['system_used_gib']=max(r.get('system_used_gib',0),h['ram']-h['free'])
        r['vram_used_mib']=max(r.get('vram_used_mib',0),h['vram']-h['available'])
        r['peak_cpu']=max(r.get('peak_cpu',0),h['load'])
        r['peak_gpu']=max(r.get('peak_gpu',0),h['util'] or 0)
        try:
            p=psutil.Process(e.proc.pid)
            r['rss']=max(r.get('rss',0),p.memory_info().rss)
            io=p.io_counters()
            r.update(read_bytes=io.read_bytes,write_bytes=io.write_bytes)
        except (AttributeError,psutil.Error):pass
        done.wait(1)

def profiles(records):
    records=[r for r in records if r.get('score',0)>0 and r['suite']==fingerprint]
    if not records:return {}
    criteria={'Extreme':lambda r:(r['params'],r['score']),'Intelligence':lambda r:(r['score'],r['first']),
        'Fast':lambda r:r['speed'],'Low memory':lambda r:-r.get('rss',10**15),
        'Context':lambda r:r['config']['ctx'],'Balanced':lambda r:r['score']*(1+min(50,r['speed'])/100)+.25*r['first']}
    return {k:max(records,key=v)['config'] for k,v in criteria.items()}

def tune(emit,full=False):
    e.stop()
    host=e.hardware()
    signature=[host[k] for k in ('cpu','threads','gpu','ram','vram')]
    candidates=[k for k in e.catalog if k!='deepseek' and not k.startswith('helper-') and e.ready(k)]
    if not candidates:raise RuntimeError('Install a standard model first')
    if st.sandbox({},'python -V','python:3.12-alpine')[0]:raise RuntimeError('Check Docker')
    selected=tasks if full else [tasks[0],tasks[1],tasks[3]]
    for name in candidates:
        for s in variants(name):
            row=e.catalog[name]
            ident=json.dumps([signature,s,fingerprint,full,row['revision'],e.cfg,'b13359'],sort_keys=True)
            with db() as c:
                found=c.execute('select data from runs where id=?',(ident,)).fetchone()
            r=json.loads(found[0]) if found else dict(config=s,suite=fingerprint,host=signature,params=row['params'],revision=row['revision'],
                bytes=row['size'],bpw=row['size']*8/(row['params']*1e9),full=full,results=[])
            if 'score' in r:continue
            r.pop('error',None)
            emit('phase',str(s))
            done=threading.Event()
            thread=threading.Thread(target=sample,args=(done,r),daemon=True)
            thread.start()
            try:
                begin=time.monotonic()
                e.start(s)
                r['load_seconds']=time.monotonic()-begin
                for rep in range(2):
                    for ix,t in enumerate(selected):
                        if e.cancel.is_set():raise InterruptedError()
                        if rep*len(selected)+ix<len(r['results']):continue
                        emit('log',f"{name} · run {rep+1} · {t['name']}")
                        start=time.monotonic()
                        result=solve(t,emit,rep)
                        result.update(seconds=time.monotonic()-start,rep=rep)
                        r['results'].append(result)
                        record(ident,r)
                data=r['results']
                r['score']=statistics.mean(int(x['passed']) for x in data)
                r['first']=statistics.mean(int(x['first']) for x in data)
                r['speed']=statistics.median(m.get('predicted_per_second',m.get('completion_tokens',0)/m['elapsed']) for x in data for m in x['metrics'])
            except InterruptedError:raise
            except Exception as exc:
                r['error']=str(exc)
                emit('log',str(exc))
            finally:
                done.set()
                thread.join()
                e.stop()
                record(ident,r)
            best=profiles([x for x in rows() if x['host']==signature and x['full']==full])
            if best:e.safeio.save_json(e.STATE/'profiles.json',best,backup=True)
    e.message('Sweep complete. Review results before trusting rankings.')
