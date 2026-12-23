"""Explicit, resumable, local-only 671B timing sweep. Never execute generated code."""
import hashlib
import json
import math
import os
import socket
import statistics
import time
import engine as e
import gpu671
import deep

# Fixed work in each comparison. No sampled code or private prompts are stored.
PROMPTS=[
    'Complete this Python source:\nfrom collections import defaultdict\n\ndef group_by(items, key):\n    """Group items preserving their input order."""\n',
    'Complete this Python source:\nfrom heapq import heappush, heappop\n\ndef topo_sort(dependencies):\n    """Lexicographic topological sort. Raise ValueError on cycles."""\n',
    'Continue this SQL schema:\nCREATE TABLE tasks (id INTEGER PRIMARY KEY, status TEXT NOT NULL, updated_at INTEGER NOT NULL);\nCREATE INDEX ',
]
# Long enough for the prompt batch width to matter.
PROMPTS.append('Review this Python module, then continue it:\n'+''.join(
    f'def step_{i}(rows, limit={i}):\n    """Keep rows whose score exceeds {i}."""\n    return [r for r in rows if r["score"]>{i}][:limit]\n\n' for i in range(24)))
N=32
REPORT=e.STATE/'speed-671b.json'

def candidates():
    opt=e.cfg['deepseek']
    base=dict(microbatch=opt['microbatch'],draft_tokens=opt.get('draft_tokens',0))
    # Reading a long prompt in wide passes loads each expert once per pass, not once per 8 tokens.
    return [base,dict(microbatch=128,draft_tokens=0),dict(microbatch=512,draft_tokens=0),dict(microbatch=16,draft_tokens=0),dict(microbatch=8,draft_tokens=2),
            dict(microbatch=4,draft_tokens=0)]

def fingerprint():
    gpu=next(g for g in gpu671.cards() if g['uuid']==e.nvidia_uuid)
    device=[gpu[k] for k in ('uuid','driver','total')]
    key=[device,'b13359-speed-v9-wide',e.cfg,e.catalog['deepseek']['revision'],PROMPTS,N,str(e.MODELS)]
    return hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()

def apply():
    if not REPORT.exists():
        print('No saved speed profile. Using normal NVIDIA placement.')
        return
    data=json.loads(REPORT.read_text())
    if data.get('key')==fingerprint() and data.get('winner') in candidates():
        e.cfg['deepseek'].update(data['winner'])
        print('Using local speed selection',data['winner'])
    else:print('Different hardware, settings or unfinished comparison. Using normal NVIDIA placement.')

def save(doc):
    tmp=REPORT.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc,indent=2))
    os.replace(tmp,REPORT)

def measure(prompt,count=N):
    start=time.monotonic()
    with gpu671.Activity(e) as activity:
        with e.request('/completion',dict(prompt=prompt,n_predict=count,cache_prompt=False,
                       temperature=0,seed=42,ignore_eos=True,stream=False),timeout=3600) as r:
            response=json.load(r)
    elapsed=time.monotonic()-start
    t=response['timings']
    n=t['predicted_n']
    if n<count or n>count+4 or t.get('cache_n',0)>1 or t['predicted_ms']<=0:
        raise ValueError('Unexpected token count or prompt reuse')
    if not math.isfinite(t['predicted_ms']):raise ValueError('Invalid timing')
    return dict(seconds=elapsed,generated=n,draft_n=t.get('draft_n',0),draft_accepted=t.get('draft_n_accepted',0),decode_tps=n*1000/t['predicted_ms'],
                prompt_tokens=t['prompt_n'],prompt_ms=t['prompt_ms'],**activity.result)

def tune():
    if e.cfg['server_path'] or e.cfg['deepseek'].get('trace'):
        raise ValueError('Use stock b13359 with tracing off for comparable measurements.')
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',17842))==0:
            raise RuntimeError('Close the running llama-server first.')
    opts=e.cfg['deepseek']
    original=opts.copy()
    key=fingerprint()
    doc=dict(key=key,runs=[],winner=None)
    if REPORT.exists():
        prior=json.loads(REPORT.read_text())
        if prior.get('key')==key:doc=prior
    variants=candidates()
    print('Explicit 671B timing run. Up to six model loads, four prompts per load. Ctrl+C stops.')
    for spec in variants:
        if any(r['settings']==spec and 'seconds' in r for r in doc['runs']):continue
        opts.update(spec)
        row={'settings':spec}
        print('Comparing',spec,flush=True)
        try:
            start=time.monotonic()
            gpu671.launch(e,deep,'stream','Speed comparison')
            row['load_s']=time.monotonic()-start
            if e.active.get('retry') or not e.active['cache']:
                raise RuntimeError('Placement fallback, excluded from comparison')
            row['gpu_cache_mib']=e.active['cache']
            row['samples']=[]
            for prompt in PROMPTS:
                result=measure(prompt)
                row['samples'].append(result)
                print('Elapsed',round(result['seconds'],2),'s, decode',round(result['decode_tps'],3),'tokens/s',flush=True)
            if spec['draft_tokens'] and not any(x['draft_n'] for x in row['samples']):
                raise RuntimeError('No drafts were offered, excluded from comparison')
            row['seconds']=sum(x['seconds'] for x in row['samples'])
            row['median_decode_tps']=statistics.median(x['decode_tps'] for x in row['samples'])
        except Exception as err:
            row['error']=str(err)[:300]
            print('Excluded:',row['error'],flush=True)
        finally:
            e.stop()
            opts.update(original)
        doc['runs']=[r for r in doc['runs'] if r['settings']!=spec]+[row]
        doc['winner']=None
        save(doc)
        if e.memory()[1]/e.G<e.reserve_ram()+1:
            print('Paused for low available RAM. Resume with the same command.')
            return
    valid=[r for r in doc['runs'] if 'seconds' in r]
    base=next((r for r in valid if r['settings']==variants[0]),None)
    if not base:raise RuntimeError('Baseline incomplete. See state/speed-671b.json.')
    # Require lower total request time, at least three wins and no large decode regression.
    winners=[r for r in valid if r['seconds']<=base['seconds']*.95
             and r['median_decode_tps']>=base['median_decode_tps']*.95
             and sum(a['seconds']<b['seconds'] for a,b in zip(r['samples'],base['samples']))>=3]
    doc['winner']=min(winners or [base],key=lambda r:r['seconds'])['settings']
    save(doc)
    print('Local selection',doc['winner'],'Use Fast-671B to apply.')
