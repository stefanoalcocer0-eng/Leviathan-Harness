"""Accept or reject one speed option on this computer. Paired runs, held-out prompts, no estimates.

A candidate is chosen on TUNE prompts and must then win again on HOLDOUT prompts that
played no part in choosing it. Options marked exact must also reproduce the control text.
"""
import hashlib,json,random,statistics,threading,time
import engine as e
import safeio

REPORT='measured.json'
CODE='def total(rows):\n    result=0\n    for row in rows:\n        result+=row["price"]*row["count"]\n    return result\n\ndef names(rows):\n    return [row["name"] for row in rows]\n'
TUNE=['Write a Python function that merges overlapping integer intervals.',
      'Return this file with a discount argument added to total. Output the whole file.\n'+CODE,
      'Explain in three sentences when a hash map lookup is slower than a list scan.',
      'Write a Python function that parses "1h30m" style durations into seconds.']
HOLDOUT=['Write a Python function that returns the longest common prefix of a list of strings.',
         'Return this file with names sorted alphabetically. Output the whole file.\n'+CODE,
         'Describe two failure cases of a file lock that uses an existence check.',
         'Write a Python LRU cache class with get and put.',
         'Rename the function total to revenue in this file. Output the whole file.\n'+CODE,
         'Write a SQL query that finds customers without orders.']
# name: (engine setting overrides, extra server flags, output must match the control)
VARIANTS={
    'draft-map-k-4':({},['--spec-type','ngram-map-k','--spec-ngram-map-k-size-n',6,'--spec-ngram-map-k-size-m',4],True),
    'draft-map-k-16':({},['--spec-type','ngram-map-k','--spec-ngram-map-k-size-n',6,'--spec-ngram-map-k-size-m',16],True),
    'kv-f16':({'kv':'f16'},[],False),
    'half-threads':({'threads':'half'},[],True),
}

# Only for models with a draft head. They are compared against the shipped setting of three drafted tokens.
HEADS={
    'mtp-off':({},['--spec-type','none'],True),
    'mtp-2':({},['--spec-draft-n-max',2],True),
    'mtp-5':({},['--spec-draft-n-max',5],True),
    'mtp-map-k':({},['--spec-type','draft-mtp,ngram-map-k','--spec-ngram-map-k-size-n',6,'--spec-ngram-map-k-size-m',16],True),
}
def options(name):return {**VARIANTS,**HEADS} if e.catalog[name].get('tuned') else VARIANTS

def interval(ratios,seed=7,rounds=4000):
    """Bootstrap range for the geometric mean time ratio, candidate over control."""
    import math
    logs=[math.log(r) for r in ratios]
    rng=random.Random(seed)
    means=sorted(statistics.fmean(rng.choices(logs,k=len(logs))) for _ in range(rounds))
    return tuple(round(math.exp(means[int(rounds*q)]),4) for q in (.025,.5,.975))

def decide(control,candidate,exact):
    """Rows are keyed by (prompt, repeat). Any missing row, mismatch or weak gain is a rejection."""
    if not control or set(control)!=set(candidate):return dict(accepted=False,reason='incomplete runs')
    if any(control[k]['tokens']<=0 or candidate[k]['tokens']<=0 for k in control):return dict(accepted=False,reason='empty output')
    changed=sum(control[k]['text']!=candidate[k]['text'] for k in control)
    if exact and changed:return dict(accepted=False,reason=f'{changed} outputs differ from the control')
    # Time per token, so that a shorter answer cannot pass as a faster model.
    ratios=[(candidate[k]['seconds']/candidate[k]['tokens'])/(control[k]['seconds']/control[k]['tokens']) for k in sorted(control)]
    low,mid,high=interval(ratios)
    row=dict(time_ratio=mid,range95=[low,high],speedup=round(1/mid,3),worst_prompt_ratio=round(max(ratios),3),outputs_changed=changed)
    if high>=.98:return dict(row,accepted=False,reason='no reliable gain of at least 2%')
    if max(ratios)>1.25:return dict(row,accepted=False,reason='one prompt became over 25% slower')
    if not exact:return dict(row,accepted=False,reason='faster, but output can change. Needs a quality run before use')
    return dict(row,accepted=True,reason='faster on every requirement')

def ask(prompt,limit):
    begin=time.monotonic()
    body=dict(messages=[dict(role='user',content=prompt)],temperature=0,seed=42,max_tokens=limit,stream=False,cache_prompt=False)
    with e.request('/v1/chat/completions',body,timeout=3600) as r:reply=json.load(r)
    choice=reply['choices'][0]['message']
    t=reply.get('timings') or {}
    return dict(seconds=time.monotonic()-begin,tokens=reply.get('usage',{}).get('completion_tokens') or t.get('predicted_n',0),
                text=hashlib.sha256(((choice.get('reasoning_content') or '')+'\0'+(choice.get('content') or '')).encode()).hexdigest(),
                draft_n=t.get('draft_n',0),draft_accepted=t.get('draft_n_accepted',0),decode_tps=t.get('predicted_per_second'))

def series(base,name,prompts,repeats,limit):
    """One model load. The first request warms the page cache and is discarded."""
    changes,flags,_=options(base['name']).get(name,({},[],True))
    s=dict(base,extra=base.get('extra',[])+flags,**{k:v for k,v in changes.items() if v!='half'})
    if changes.get('threads')=='half':s['threads']=max(1,base['threads']//2)
    done=threading.Event()
    usage={}
    def watch():
        while not done.is_set():
            try:usage['peak_rss_mib']=max(usage.get('peak_rss_mib',0),e.psutil.Process(e.proc.pid).memory_info().rss>>20)
            except (AttributeError,e.psutil.Error):pass
            done.wait(.5)
    try:
        e.start(s)
        threading.Thread(target=watch,daemon=True).start()
        ask('Reply with OK.',8)
        rows={(i,r):ask(p,limit) for r in range(repeats) for i,p in enumerate(prompts)}
    finally:
        done.set()
        e.stop()
    return rows,usage

def compare(base,name,prompts,repeats,limit):
    """Control, candidate, candidate, control. Drift such as heat hits both sides equally."""
    a1,mem_a=series(base,'control',prompts,repeats,limit)
    b1,mem_b=series(base,name,prompts,repeats,limit)
    b2,_=series(base,name,prompts,repeats,limit)
    a2,_=series(base,'control',prompts,repeats,limit)
    pack=lambda x,y:{**{(0,*k):v for k,v in x.items()},**{(1,*k):v for k,v in y.items()}}
    control,candidate=pack(a1,a2),pack(b1,b2)
    # If the control cannot repeat itself, an exactness claim is untestable here.
    unstable=sum(a1[k]['text']!=a2[k]['text'] for k in a1)
    result=decide(control,candidate,options(base['name'])[name][2])
    if unstable:result.update(accepted=False,reason=f'control output varied on {unstable} prompts, cannot verify exactness')
    if name.startswith('draft') and not any(v['draft_n'] for v in candidate.values()):
        result.update(accepted=False,reason='no drafts were offered')
    return dict(result,control_memory=mem_a,candidate_memory=mem_b)

def key(base):
    h=e.hardware()
    return hashlib.sha256(json.dumps(['measure-1',base,options(base['name']),TUNE,HOLDOUT,e.catalog[base['name']]['revision'],
        [h[k] for k in ('cpu','threads','gpu','ram','vram')],e.cfg.get('server_path')],sort_keys=True).encode()).hexdigest()

def run(model,repeats=2,limit=192):
    base=e.settings(model,'Balanced')
    out=e.STATE/REPORT
    saved=safeio.load_json(out,{}) or {}
    ident=key(base)
    doc=saved.get(ident) or dict(measured=True,model=model,base=base,tune={},holdout={},winner=None)
    def keep():
        saved[ident]=doc
        safeio.save_json(out,saved,backup=True)
    for name in options(model):
        if name in doc['tune']:continue # Resume after interruption.
        print('Tuning',name,flush=True)
        try:doc['tune'][name]=compare(base,name,TUNE,repeats,limit)
        except InterruptedError:raise
        except (OSError,RuntimeError,ValueError) as err:doc['tune'][name]=dict(accepted=False,reason='failed: '+str(err)[:200])
        print(' ',doc['tune'][name]['reason'],flush=True)
        keep()
    passed=[n for n,r in doc['tune'].items() if r['accepted']]
    if passed:
        best=min(passed,key=lambda n:doc['tune'][n]['time_ratio'])
        if best not in doc['holdout']:
            print('Held-out check',best,flush=True)
            doc['holdout'][best]=compare(base,best,HOLDOUT,repeats,limit)
        doc['winner']=best if doc['holdout'][best]['accepted'] else None
    keep()
    if doc['winner']:print('Accepted',doc['winner'],'speedup on held-out prompts',doc['holdout'][doc['winner']]['speedup'])
    else:print('No option beat the control on held-out prompts. Keeping normal settings.')
    return doc

def apply(s):
    """Use a winner only for the exact settings, model and hardware that were measured."""
    doc=(safeio.load_json(e.STATE/REPORT,{}) or {}).get(key(s))
    if not doc or doc.get('winner') not in options(s['name']):return s
    changes,flags,_=options(s['name'])[doc['winner']]
    s=dict(s,extra=s.get('extra',[])+flags,measured=doc['winner'])
    if changes.get('threads')=='half':s['threads']=max(1,s['threads']//2)
    return s
