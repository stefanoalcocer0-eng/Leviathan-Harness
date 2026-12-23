"""Opt-in local record of solved tasks, for one worked example in later prompts and for training a model later.

Off unless "learn" is true in config.json. Nothing is uploaded. A solution is kept only after its tests
were real (existing project tests or an example the owner confirmed) and the owner applied it.
"""
import hashlib,json,math,os,time
from collections import Counter
import engine as e, studio as st

LIMIT=2000
pending={}

def file():return e.STATE/'solved.jsonl'

def rows():
    try:lines=file().read_text(encoding='utf8').splitlines()[-LIMIT:]
    except OSError:return []
    out=[]
    for line in lines:
        try:
            r=json.loads(line)
            if isinstance(r,dict) and isinstance(r.get('goal'),str) and isinstance(r.get('diff'),str):out.append(r)
        except ValueError:continue
    return out

def fingerprint(changes):return hashlib.sha256(json.dumps(changes,sort_keys=True).encode()).hexdigest()

def offer(project,goal,files,changes,winner,evidence,example=''):
    """Remember a finished task until the owner applies or replaces it."""
    pending.clear()
    if not e.cfg.get('learn') or not evidence:return
    names=[k for k in changes if k in files]
    pending.update(key=fingerprint(changes),row=dict(schema='leviathan.solved/1',time=int(time.time()),goal=goal,
        # A salted name keeps whole projects on one side of a later train and test split.
        group=hashlib.sha256((salt()+project).encode()).hexdigest()[:16],
        before={k:files[k] for k in names},after=changes,diff=st.diff(files,changes),model=winner,evidence=evidence,
        # Work that leaned on a remembered example is never used as an example itself.
        generation=1+bool(example)))

def salt():
    path=e.STATE/'learn-salt'
    if not path.exists():e.safeio.write(path,os.urandom(16).hex())
    return path.read_text()

def applied(changes):
    """Called when the owner saves staged edits. Returns True if the task was kept."""
    row=dict(pending)
    pending.clear()
    if not row or row['key']!=fingerprint(changes):return False
    text=json.dumps(row['row'])
    try:
        for part in (row['row']['goal'],row['row']['diff']):st.check(part)
    except ValueError:return False # Looks like it contains a secret, or is too large.
    keep=[json.dumps(r) for r in rows() if (r['goal'],r['diff'])!=(row['row']['goal'],row['row']['diff'])][-LIMIT+1:]
    e.safeio.write(file(),'\n'.join([*keep,text])+'\n')
    if os.name!='nt':file().chmod(0o600)
    return True

def forget():
    for name in ('solved.jsonl','learn-uses.jsonl','learn-salt'):(e.STATE/name).unlink(missing_ok=True)

def helps():
    """False once 40 uses solve no more often than the tasks deliberately run without an example."""
    try:lines=[json.loads(x) for x in (e.STATE/'learn-uses.jsonl').read_text().splitlines()[-400:]]
    except (OSError,ValueError):return True
    rate={}
    for used in (True,False):
        got=[x['solved'] for x in lines if x['used']==used]
        rate[used]=(sum(got)+1)/(len(got)+2),len(got)
    return rate[True][1]<40 or rate[False][1]<5 or rate[True][0]>rate[False][0]

def example(goal):
    """One clearly similar solved task, or nothing. About one task in ten goes without, as a control."""
    if not e.cfg.get('learn') or not helps():return '',False
    table=[r for r in rows() if r.get('generation')==1 and len(r['diff'])<=600]
    words=[st.parts(r['goal']+' '+' '.join(r['after'])) for r in table]
    want=st.parts(goal)
    seen=Counter(w for x in words for w in x)
    def score(x):return sum(math.log(1+len(table)/seen[w]) for w in want&x)/math.sqrt(1+len(x))
    ranked=sorted(((score(x),i) for i,x in enumerate(words)),reverse=True)
    if not ranked or len(want&words[ranked[0][1]])<2 or (len(ranked)>1 and ranked[0][0]<1.5*ranked[1][0]):return '',False
    if int(hashlib.sha256(goal.encode()).hexdigest(),16)%10==0:return '',True
    r=table[ranked[0][1]]
    return 'A similar task solved earlier, as a style guide only\n'+r['goal'][:200]+'\n'+r['diff'],True

def used(shown,solved):
    try:
        with (e.STATE/'learn-uses.jsonl').open('a') as f:f.write(json.dumps(dict(used=bool(shown),solved=bool(solved)))+'\n')
    except OSError:pass

def export(path):
    """Chat-format training and held-out files, split by project."""
    from edits import RULE
    counts=Counter()
    out={'train':[],'heldout':[]}
    for r in rows():
        side='heldout' if int(r['group'],16)%5==0 else 'train'
        text='Project\n'+''.join(f'\nFILE {k}\n{v}' for k,v in r['before'].items())+'\nTask\n'+r['goal']
        # New files in full, existing files as one exact replacement per changed region.
        answer={k:v if k not in r['before'] else regions(r['before'][k],v) for k,v in r['after'].items()}
        if any(v is None for v in answer.values()):continue
        out[side].append(json.dumps(dict(messages=[dict(role='system',content=RULE),dict(role='user',content=text),dict(role='assistant',content=json.dumps(answer))],
                                         meta=dict(group=r['group'],model=r['model'],evidence=r['evidence']))))
        counts[side]+=1
    for side,lines in out.items():e.safeio.write(path.with_name(path.name+'-'+side+'.jsonl'),''.join(x+'\n' for x in lines))
    return dict(counts)

def regions(old,new):
    """Turn a full rewrite into the compact old/new edits the models are asked for. None if not expressible."""
    import difflib
    from edits import parse
    a,b=old.splitlines(True),new.splitlines(True)
    ops=[]
    for tag,i,j,x,y in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        if tag=='equal':continue
        for pad in range(1,30):
            lo,hi=max(0,i-pad),min(len(a),j+pad)
            piece=''.join(a[lo:hi])
            if piece.strip() and old.count(piece)==1:break
        else:return None
        ops.append(dict(old=piece,new=''.join(a[lo:i])+''.join(b[x:y])+''.join(a[j:hi])))
    try:return ops if parse(json.dumps({'f':ops}),{'f':old},True)['f']==new else None
    except ValueError:return None
