"""Find an input on which candidate edits behave differently, so a person can settle it.

Candidates run side by side in one sandbox call. No model time is used. Only plain Python data
is compared, and a confirmed output becomes a real test.
"""
import ast,copy,inspect,json,re,secrets
import studio as st, edits as patches

LIMIT=120 # Inputs per comparison.

class Opaque(Exception):pass
def canon(x,depth=0):
    if depth>6:raise Opaque
    if x is None or type(x) in (bool,int,str,bytes):return repr(x)
    if type(x) is float:return repr(float('%.12g'%x))
    if type(x) in (list,tuple):
        s=', '.join(canon(v,depth+1) for v in x)
        return '['+s+']' if type(x) is list else '('+s+(',)' if len(x)==1 else ')')
    if type(x) in (set,frozenset):return '{'+', '.join(sorted(canon(v,depth+1) for v in x))+'}' if x else 'set()'
    if type(x) is dict:return '{'+', '.join(sorted(canon(k,depth+1)+': '+canon(v,depth+1) for k,v in x.items()))+'}'
    raise Opaque

# Runs inside the sandbox. The parent starts each candidate twice with different hash seeds.
PROBE=r'''
import ast,copy,importlib,json,os,signal,subprocess,sys,time
CANON_HERE
class Slow(BaseException):pass
def late(*a):raise Slow
def child(i,name):
    job=json.load(open('_probe.json'))
    real=os.path.abspath(name)
    os.chdir('v%d'%i);sys.path.insert(0,os.getcwd())
    signal.signal(signal.SIGALRM,late)
    got=[];slow=0
    for name,func,src in job['calls']:
        if slow>4:got.append('?');continue
        try:
            signal.setitimer(signal.ITIMER_REAL,.25)
            f=getattr(importlib.import_module(name),func)
            args=ast.literal_eval(src);before=canon(args)
            value=f(*args)
            after=canon(args)
            text='@'+after if value is None and after!=before else canon(value)
        except Slow:text='!timeout';slow+=1
        except Opaque:text='?'
        except BaseException as e:text='!'+type(e).__name__
        finally:signal.setitimer(signal.ITIMER_REAL,0)
        got.append(text)
    json.dump(got,open(real,'w'))
def group():
    # Forking from a warm interpreter saves a Python start per variant.
    seed,end=int(sys.argv[1]),float(sys.argv[2]);job=json.load(open('_probe.json'))
    for i in range(job['variants'] if seed==1 else job['stable']):
        pid=os.fork()
        if not pid:
            try:child(i,'_out%d_%d.json'%(seed,i))
            finally:os._exit(0)
        stop=min(end,time.time()+8)
        while os.waitpid(pid,os.WNOHANG)[0]==0:
            if time.time()>stop:
                os.kill(pid,signal.SIGKILL);os.waitpid(pid,0);break
            time.sleep(.002)
def main():
    job=json.load(open('_probe.json'));end=time.time()+40;table=[];index={};values=[]
    for seed in ('1','2'):
        try:subprocess.run([sys.executable,'-P','_probe.py',seed,str(end)],timeout=max(1,end+2-time.time()),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=dict(os.environ,PYTHONHASHSEED=seed))
        except subprocess.TimeoutExpired:pass
    for i in range(job['variants']):
        runs=[]
        for seed in (1,2)[:2 if i<job['stable'] else 1]:
            try:runs.append(json.load(open('_out%d_%d.json'%(seed,i))))
            except (OSError,ValueError):runs.append(None)
        row=[]
        for k in range(len(job['calls'])):
            a,b=[r[k] if r else '?' for r in (runs*2)[:2]]
            v=a if a==b and len(a)<=160 else '?'
            if v not in index:index[v]=len(values);values.append(v)
            row.append(index[v])
        table.append(row)
    print('\n'+job['nonce']+json.dumps([values,table],separators=(',',':')))
if len(sys.argv)>1:group()
else:main()
'''.replace('CANON_HERE','class Opaque(Exception):pass\n'+inspect.getsource(canon))

def functions(text):
    try:tree=ast.parse(text)
    except (SyntaxError,ValueError,RecursionError):return {}
    return {n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}

def istest(name):return bool(re.search(r'(?i)(^|/)(test|spec)|_test\.',name))

def targets(files,candidates):
    """Functions every candidate defines and at least one changed."""
    found=[]
    for name in sorted(set().union(*candidates)):
        if not name.endswith('.py') or istest(name):continue
        old=functions(files.get(name,''))
        new=[functions({**files,**c}.get(name,'')) for c in candidates]
        for func in set.intersection(*map(set,new)):
            nodes=[n[func] for n in new]
            if func.startswith('_') or any(n.args.kwonlyargs and None in n.args.kw_defaults for n in nodes):continue
            if any(func not in old or ast.dump(n)!=ast.dump(old[func]) for n in nodes):found.append((name,func,nodes[0]))
    return found[:4]

def edges(v):
    """Nearby values of the same type, where mistakes tend to hide."""
    if type(v) is bool:return [not v]
    if type(v) is int:return [0,1,-1,v+1,v-1,-v,10*v]
    if type(v) is float:return [0.,-v,v/2,v+1]
    if type(v) is str:return ['',' ','a',v[::-1],v.upper(),v+v,' '+v,v[:1]]
    if type(v) in (list,tuple):
        t=type(v);out=[t(),v[:1],v[::-1],v+v,v[1:]]
        if v and type(v[0]) in (int,str,float):out+=[t([x])+v[1:] for x in edges(v[0])[:3]]
        return out
    if type(v) is dict:return [{},dict(list(v.items())[:1])]
    if type(v) is set:return [set()]
    return []

def inputs(func,node,texts):
    """Arguments seen in tests, docs and the request, then small variations of them."""
    seen=[]
    def add(args):
        try:
            args=tuple(args);src=repr(args)
            if len(src)<=160 and ast.literal_eval(src)==args and src not in seen:seen.append(src)
        except (ValueError,SyntaxError,TypeError,RecursionError,MemoryError):pass
    for text in texts:
        trees=[]
        try:trees=[ast.parse(text)]
        except (SyntaxError,ValueError,RecursionError):
            for m in re.finditer(re.escape(func)+r'\([^\n]{0,160}?\)',text):
                try:trees.append(ast.parse(m[0]))
                except (SyntaxError,ValueError):pass
        for tree in trees:
            for call in ast.walk(tree):
                if isinstance(call,ast.Call) and not call.keywords and getattr(call.func,'id',getattr(call.func,'attr',''))==func:
                    try:add(ast.literal_eval(a) for a in call.args)
                    except (ValueError,TypeError,SyntaxError):pass
    if not seen:
        need=len(node.args.args)-len(node.args.defaults)
        pool=[[0,1,2,-1,7],['','a','abc','Hello World'],[[],[1],[3,1,2],[2,2]],[{},{'a':1}]]
        for kind in pool:
            for i,v in enumerate(kind):
                if need:add([v]+[kind[(i+j)%len(kind)] for j in range(1,need)])
        if not need:add([])
    base=[ast.literal_eval(s) for s in seen[:40]]
    for step in range(12):
        for args in base:
            for i,v in enumerate(args):
                near=edges(v)
                if step<len(near) and len(seen)<LIMIT:add(args[:i]+(near[step],)+args[i+1:])
    return seen[:LIMIT]

def mutants(text,names,count=24):
    """Small deliberate bugs. An input that exposes many of them is worth asking about."""
    out=[]
    tree=ast.parse(text)
    swap={ast.Lt:ast.LtE,ast.LtE:ast.Lt,ast.Gt:ast.GtE,ast.GtE:ast.Gt,ast.Eq:ast.NotEq,ast.NotEq:ast.Eq,ast.Add:ast.Sub,ast.Sub:ast.Add,ast.Mult:ast.Add,ast.And:ast.Or,ast.Or:ast.And}
    calls={'min':'max','max':'min','sorted':'list','set':'list','abs':'int'}
    sites=[]
    for n in tree.body:
        if not isinstance(n,ast.FunctionDef) or n.name not in names:continue
        for i,x in enumerate(ast.walk(n)):
            if (isinstance(x,ast.Compare) and type(x.ops[0]) in swap) or (isinstance(x,(ast.BinOp,ast.BoolOp)) and type(x.op) in swap):sites.append((n.name,i,0))
            elif isinstance(x,ast.Constant) and type(x.value) is int:sites+=[(n.name,i,1),(n.name,i,-1)]
            elif isinstance(x,ast.If):sites+=[(n.name,i,0),(n.name,i,1)]
            elif isinstance(x,ast.Call) and getattr(x.func,'id','') in calls:sites.append((n.name,i,0))
    step=max(1.,len(sites)/count)
    for name,i,how in [sites[int(j*step)] for j in range(min(count,len(sites)))]:
        t=copy.deepcopy(tree)
        x=list(ast.walk(next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name==name)))[i]
        if isinstance(x,ast.Compare):x.ops[0]=swap[type(x.ops[0])]()
        elif isinstance(x,(ast.BinOp,ast.BoolOp)):x.op=swap[type(x.op)]()
        elif isinstance(x,ast.Constant):x.value+=how
        elif isinstance(x,ast.Call):x.func.id=calls[x.func.id]
        # Losing a branch altogether is a common mistake, so try that as well as inverting it.
        else:x.test=ast.UnaryOp(ast.Not(),x.test) if not how else ast.Constant(False)
        out.append(ast.unparse(ast.fix_missing_locations(t)))
    return out

def ignored(files,changes):
    """Arguments a changed function never reads. Often a forgotten case."""
    out=[]
    for name,func,node in targets(files,[changes]):
        used={x.id for x in ast.walk(node) if isinstance(x,ast.Name)}
        stub=all(isinstance(x,(ast.Pass,ast.Raise,ast.Expr)) for x in node.body)
        out+=[f'{func} never uses {a.arg}' for a in node.args.args if a.arg not in used and not a.arg.startswith('_') and a.arg not in ('self','cls') and not stub]
    return out[:3]

def call(func,src):return f"{func}({src[1:-2] if src.endswith(',)') else src[1:-1]})"

def effects(files,changes,goal,seen=None):
    """Two inputs whose result this edit changes and one it leaves alone, chosen to expose likely bugs."""
    return [f'{call(*seen.calls[k][1:])} {show(seen.out[0][k])[:120]} '+('(same as before)' if seen.out[0][k]==seen.old[k] else f'(before: {show(seen.old[k])[:120]})')
            for seen,k in telling(files,changes,goal,seen)]

def telling(files,changes,goal,seen=None):
    if not any(k in files and k.endswith('.py') and not istest(k) for k in changes):return []
    seen=seen or Comparison(files,[changes],goal)
    if not getattr(seen,'usable',None):return []
    out,left,picked=seen.out[0],set(range(len(seen.mutant))),[]
    moved=[k for k in seen.usable if seen.old[k] not in ('?','!AttributeError','!ModuleNotFoundError') and out[k]!=seen.old[k]]
    still=[k for k in seen.usable if out[k]==seen.old[k]]
    for pool in (moved,moved,still if moved else []):
        if not pool:continue
        k=max(pool,key=lambda k:(sum(seen.mutant[m][k]!=out[k] for m in left),-len(seen.calls[k][2])))
        pool.remove(k)
        picked.append(k)
        left-={m for m in left if seen.mutant[m][k]!=out[k]}
    return [(seen,k) for k in picked]

def crashes(files,changes,goal,seen=None):
    """The first input the old code handled and the new code does not, or ''. Deliberate errors are exempt."""
    if not any(k in files and k.endswith('.py') for k in changes):return ''
    if re.search(r'(?i)\b(rais|reject|error|exception|invalid|validat|forbid|refus)',goal):return ''
    seen=seen() if seen else Comparison(files,[changes],goal,bugs=False)
    if not getattr(seen,'usable',None):return ''
    meant=set()
    for k,text in changes.items():
        try:meant|={getattr(getattr(x.exc,'func',x.exc),'id','') for x in ast.walk(ast.parse(text)) if isinstance(x,ast.Raise)} if k.endswith('.py') else set()
        except (SyntaxError,ValueError,RecursionError):pass
    for (_,func,src),old,new in zip(seen.calls,seen.old,seen.out[0]):
        if old[0] not in '!?' and new[0]=='!' and new[1:] not in meant:
            return f'{call(func,src)} worked before this edit and now '+show(new)
    return ''

def module(name):return name[:-3].replace('/','.').removesuffix('.__init__')

class Comparison:
    """Outputs of every candidate, the old code and deliberate mutants on the same inputs."""
    def __init__(self,files,candidates,goal,bugs=True):
        self.candidates=candidates
        self.calls=[]
        self.caught=set()
        self.planted=[] # (file, text) of each deliberate bug, in the order of self.mutant.
        found=targets(files,candidates)
        if not found:return
        texts=[goal]+[t for k,t in files.items() if istest(k)]+[t for c in candidates for k,t in c.items() if istest(k)]
        texts+=[ast.get_docstring(n) or '' for _,_,n in found]
        for name,func,node in found:self.calls+=[(module(name),func,s) for s in inputs(func,node,texts)[:LIMIT//len(found)]]
        variants=[{**files,**c} for c in candidates]+[files]
        small=bugs and sum(map(len,variants[0].values()))<300000
        whole=variants[0]
        for name in {f[0] for f in found} if small else ():
            self.planted+=[(name,m) for m in mutants(whole[name],{f[1] for f in found if f[0]==name},24//len({f[0] for f in found}))]
        variants+=[{**whole,name:m} for name,m in self.planted]
        nonce=secrets.token_hex(12)
        box={f'v{i}/{k}':v for i,tree in enumerate(variants) for k,v in tree.items() if k.endswith(('.py','.json','.txt','.toml','.csv'))}
        box.update({'_probe.py':PROBE,'_probe.json':json.dumps(dict(calls=self.calls,variants=len(variants),stable=len(candidates),nonce=nonce))})
        try:
            _,out=st.sandbox(box,'python -P _probe.py')
            values,table=json.loads(out.rsplit(nonce,1)[1].splitlines()[0])
        except (TimeoutError,IndexError,ValueError):self.calls=[];return
        rows=[[values[i] for i in row] for row in table]
        n=len(candidates)
        self.out,self.old,self.mutant=rows[:n],rows[n],rows[n+1:]
        # Ignore unstable or incomparable results, and inputs nobody can handle.
        self.usable=[k for k in range(len(self.calls)) if all(r[k]!='?' for r in self.out) and not all(r[k][0]=='!' for r in self.out)]
    def groups(self,live):
        found={}
        for i in live:found.setdefault(tuple(self.out[i][k] for k in self.usable),[]).append(i)
        return list(found.values())
    def ask(self,live,done=()):
        """The most useful question about the live candidates, or None."""
        def cost(k):
            outs=[self.out[i][k] for i in live]
            largest=max(outs.count(v) for v in outs)
            # When candidates agree, prefer an input that would expose bugs not covered by an earlier question.
            fresh=sum(m[k]!=self.out[live[0]][k] for i,m in enumerate(self.mutant) if i not in self.caught)
            return (largest,-fresh,sum(v[0]=='!' for v in outs),len(self.calls[k][2])) if len(set(outs))==1 else (largest,sum(v[0]=='!' for v in outs),-fresh,len(self.calls[k][2]))
        options=[k for k in self.usable if k not in done]
        if not options:return None
        k=min(options,key=cost)
        self.caught|={i for i,m in enumerate(self.mutant) if m[k]!=self.out[live[0]][k]}
        name,func,src=self.calls[k]
        outs=list(dict.fromkeys(self.out[i][k] for i in live))
        args=src[1:-2] if src.endswith(',)') else src[1:-1]
        return dict(k=k,call=f'{func}({args})',options=[show(v) for v in outs[:3]],values=outs[:3],before=show(self.old[k]) if self.old[k] not in ('?','!AttributeError','!ModuleNotFoundError') else '')

def show(v):
    return 'does not finish' if v=='!timeout' else 'raises '+v[1:] if v[0]=='!' else 'returns nothing, arguments become '+v[1:] if v[0]=='@' else 'returns '+v

def typed(text,values=()):
    """A person's own expected value, as plain Python data."""
    text=text.strip()
    m=re.fullmatch(r'(?:raises?\s+)?([A-Z]\w*(?:Error|Exception))',text)
    if m:return '!'+m[1]
    try:return canon(ast.literal_eval(text))
    except (ValueError,SyntaxError,Opaque):
        if text and any(v[0] in '"\'' for v in values):return repr(text)
        raise ValueError('Type a Python value such as 3, "text", [1, 2] or ValueError') from None

def suggest(seen,live,count=3):
    """Fewest inputs that would make the tests notice the planted bugs in live. Current results, for approval."""
    out,left,picked=seen.out[0],set(live),[]
    pool=[k for k in seen.usable if out[k]!='!timeout']
    while left and pool and len(picked)<count:
        k=max(pool,key=lambda k:(sum(seen.mutant[m][k]!=out[k] for m in left),out[k][0]!='!',-len(seen.calls[k][2])))
        hit={m for m in left if seen.mutant[m][k]!=out[k]}
        if not hit:break
        picked.append(k)
        left-=hit
    return [(seen.calls[k],out[k]) for k in picked]

def test_file(examples):
    """Confirmed examples as unittest source."""
    lines=['"""Examples confirmed by the project owner in Council mode."""','import importlib','import unittest','','','class ConfirmedExamples(unittest.TestCase):']
    for i,((name,func,src),value) in enumerate(examples,1):
        lines+=[f'    def test_example_{i}(self):',f'        call = getattr(importlib.import_module({name!r}), {func!r})',f'        args = {src}']
        if value=='!timeout':lines.append('        self.skipTest("confirmed as not finishing")')
        elif value[0]=='!':lines+=[f'        with self.assertRaises({value[1:]}):','            call(*args)']
        elif value[0]=='@':lines+=['        call(*args)',f'        self.assertEqual(args, {value[1:]})']
        else:lines.append(f'        self.assertEqual(call(*args), {value})')
        lines.append('')
    return '\n'.join(lines)
