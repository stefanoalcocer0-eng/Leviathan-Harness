"""Real measurement of witness.py without a model. Correct functions, buggy variants that still pass the
visible example, and an owner who always knows the right result. Bugs are mechanical, so real model bugs may differ."""
import ast,copy,random,sys,json
from multiprocessing import Pool
sys.path.append(__import__('os').path.dirname(__import__('os').path.dirname(__import__('os').path.abspath(__file__))))
import witness as w, studio as st
from tests.support import localbox
st.sandbox=localbox
# name, source, visible example calls (what a model's own weak test would contain), odd split = tune/held-out
F=[
("clamp","def clamp(x,low,high):\n    if x<low:\n        return low\n    if x>high:\n        return high\n    return x\n",["(5,0,3)"]),
("chunk","def chunk(v,n):\n    if n<1:\n        raise ValueError('n')\n    return [v[i:i+n] for i in range(0,len(v),n)]\n",["([1,2,3,4],2)"]),
("median","def median(v):\n    if not v:\n        raise ValueError('empty')\n    s=sorted(v)\n    m=len(s)//2\n    if len(s)%2==1:\n        return s[m]\n    return (s[m-1]+s[m])/2\n",["([3,1,2],)"]),
("roman","def roman(n):\n    if n<1:\n        return ''\n    out=''\n    for value,sign in ((10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')):\n        while n>=value:\n            out+=sign\n            n-=value\n    return out\n",["(7,)"]),
("is_prime","def is_prime(n):\n    if n<2:\n        return False\n    i=2\n    while i*i<=n:\n        if n%i==0:\n            return False\n        i+=1\n    return True\n",["(7,)","(8,)"]),
("dedupe","def dedupe(v):\n    out=[]\n    for x in v:\n        if x not in out:\n            out.append(x)\n    return out\n",["([1,2,2,3],)"]),
("rotate","def rotate(v,k):\n    if not v:\n        return []\n    k=k%len(v)\n    return v[k:]+v[:k]\n",["([1,2,3],1)"]),
("title","def title(s):\n    out=[]\n    for word in s.split():\n        out.append(word[0].upper()+word[1:].lower())\n    return ' '.join(out)\n",["('hello world',)"]),
("count_vowels","def count_vowels(s):\n    n=0\n    for c in s.lower():\n        if c in 'aeiou':\n            n+=1\n    return n\n",["('banana',)"]),
("leap","def leap(y):\n    if y%400==0:\n        return True\n    if y%100==0:\n        return False\n    return y%4==0\n",["(2024,)","(2023,)"]),
("gcd","def gcd(a,b):\n    while b!=0:\n        a,b=b,a%b\n    return abs(a)\n",["(12,8)"]),
("binary_search","def binary_search(v,x):\n    lo=0\n    hi=len(v)-1\n    while lo<=hi:\n        m=(lo+hi)//2\n        if v[m]==x:\n            return m\n        if v[m]<x:\n            lo=m+1\n        else:\n            hi=m-1\n    return -1\n",["([1,3,5,7],5)"]),
("merge","def merge(a,b):\n    out=[]\n    i=0\n    j=0\n    while i<len(a) and j<len(b):\n        if a[i]<=b[j]:\n            out.append(a[i])\n            i+=1\n        else:\n            out.append(b[j])\n            j+=1\n    return out+a[i:]+b[j:]\n",["([1,3],[2,4])"]),
("run_length","def run_length(s):\n    out=[]\n    for c in s:\n        if out and out[-1][0]==c:\n            out[-1][1]+=1\n        else:\n            out.append([c,1])\n    return out\n",["('aab',)"]),
("discount","def discount(price,qty):\n    total=price*qty\n    if qty>=10:\n        return total*0.9\n    if qty>=5:\n        return total*0.95\n    return total\n",["(10,2)","(10,10)"]),
("truncate","def truncate(s,n):\n    if len(s)<=n:\n        return s\n    if n<3:\n        return s[:n]\n    return s[:n-3]+'...'\n",["('hello world',8)"]),
("grade","def grade(x):\n    if x>=90:\n        return 'A'\n    if x>=80:\n        return 'B'\n    if x>=70:\n        return 'C'\n    return 'F'\n",["(95,)","(72,)"]),
("palindrome","def palindrome(s):\n    t=[c.lower() for c in s if c.isalnum()]\n    return t==t[::-1]\n",["('abba',)"]),
("moving","def moving(v,n):\n    if n<1 or n>len(v):\n        return []\n    return [sum(v[i:i+n])/n for i in range(len(v)-n+1)]\n",["([1,2,3,4],2)"]),
("fib","def fib(n):\n    a=0\n    b=1\n    for _ in range(n):\n        a,b=b,a+b\n    return a\n",["(7,)"]),
("second_max","def second_max(v):\n    s=sorted(set(v))\n    if len(s)<2:\n        return None\n    return s[-2]\n",["([4,1,3],)"]),
("digits","def digits(n):\n    n=abs(n)\n    total=0\n    while n>0:\n        total+=n%10\n        n=n//10\n    return total\n",["(123,)"]),
("overlap","def overlap(a,b,c,d):\n    return max(0,min(b,d)-max(a,c))\n",["(0,5,3,8)"]),
("compact_ranges","def compact_ranges(v):\n    out=[]\n    for x in sorted(v):\n        if out and x==out[-1][1]+1:\n            out[-1][1]=x\n        else:\n            out.append([x,x])\n    return out\n",["([1,2,3,7],)"]),
]
def bugs(src):
    """Operator, constant, branch, statement-loss, slice and call swaps. Wider than the module's own mutants."""
    t=ast.parse(src);out=set();n=len(list(ast.walk(t)))
    S={ast.Lt:ast.LtE,ast.LtE:ast.Lt,ast.Gt:ast.GtE,ast.GtE:ast.Gt,ast.Eq:ast.NotEq,ast.Add:ast.Sub,ast.Sub:ast.Add,ast.And:ast.Or,ast.Or:ast.And,ast.Mod:ast.FloorDiv,ast.FloorDiv:ast.Mod}
    for i in range(n):
        for how in range(3):
            u=copy.deepcopy(t);x=list(ast.walk(u))[i]
            if isinstance(x,ast.Compare) and type(x.ops[0]) in S and how==0:x.ops[0]=S[type(x.ops[0])]()
            elif isinstance(x,(ast.BinOp,ast.BoolOp)) and type(x.op) in S and how==0:x.op=S[type(x.op)]()
            elif isinstance(x,ast.Constant) and type(x.value) is int and how<2:x.value+=(1,-1)[how]
            elif isinstance(x,ast.Call) and getattr(x.func,'id','') in ('min','max','abs','sorted','set') and how==0:
                if x.func.id in ('min','max'):x.func.id={'min':'max','max':'min'}[x.func.id]
                else:x.func.id='list' if x.func.id!='abs' else 'int'
            elif isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and x.func.attr in ('lower','upper') and how==0:x.func.attr='strip'
            elif hasattr(x,'body') and isinstance(x.body,list) and len(x.body)>1 and how<2 and isinstance(x.body[how],(ast.If,ast.Assign)):del x.body[how]
            else:continue
            try:out.add(ast.unparse(ast.fix_missing_locations(u)))
            except Exception:pass
    out.discard(ast.unparse(t));return sorted(out)
def tests(name,truth,calls):
    env={};exec(truth,env)
    body=''.join(f'    def test_{i}(self):self.assertEqual(m.{name}{c if not c.endswith(",)") else c[:-2]+")"},{env[name](*ast.literal_eval(c))!r})\n' for i,c in enumerate(calls))
    return 'import unittest,m\nclass T(unittest.TestCase):\n'+body
def table(name,truth,wrongs,calls):
    """Which bugs pass the visible test, and how often they differ from the truth on a broad pool."""
    env={};exec(truth,env);node=ast.parse(truth).body[0]
    pool=w.inputs(name,node,[f'{name}{c}' for c in calls])
    vis=w.typed
    class A:pass
    class_=w.Comparison
    keep=[]
    old=w.mutants;w.mutants=lambda *a,**k:[]
    try:
        for s in range(0,len(wrongs),40):
            part=wrongs[s:s+40];c=class_({},[{'m.py':x,'test_m.py':tests(name,truth,calls)} for x in [truth]+part],name)
            if not getattr(c,'usable',None):continue
            at={k[2]:i for i,k in enumerate(c.calls)};see=[at[repr(ast.literal_eval(q))] for q in calls]
            for j,x in enumerate(part,1):
                if all(c.out[j][i]==c.out[0][i] for i in see) and any(c.out[j][i]!=c.out[0][i] for i in range(len(c.calls)) if c.out[0][i]!='?' and c.out[0][i][0]!='!'):keep.append(x)
    finally:w.mutants=old
    return keep
def owner(truth,name,q):
    env={};exec(truth,env)
    call=q['call'];args=eval('('+call[len(name)+1:-1]+',)') if call[len(name)+1:-1] else ()
    try:v=w.canon(env[name](*args))
    except Exception as err:v='!'+type(err).__name__
    return v
def play(name,truth,cands,calls,asks=2,seed=0):
    """Returns (picked index or None, questions)."""
    c=w.Comparison({},[{'m.py':x,'test_m.py':tests(name,truth,calls)} for x in cands],'Write '+name)
    if not getattr(c,'usable',None):return 0,0,None
    live=list(range(len(cands)));done=set();n=0
    agree=len(c.groups(live))==1
    while n<asks:
        q=c.ask(live,done)
        if not q:break
        n+=1;done.add(q['k']);v=owner(truth,name,q);live=[i for i in live if c.out[i][q['k']]==v]
        if not live:return None,n,agree
    return live[0],n,agree
def job(a):
    i,seed=a;name,src,calls=F[i];g=random.Random(f'{i}/{seed}');truth=ast.unparse(ast.parse(src))
    keep=KEEP[name];r=[]
    for b in g.sample(keep,min(5,len(keep))):
        order=[truth,b];g.shuffle(order)
        if len(sys.argv)<4:p,n,_=play(name,truth,order,calls);r.append(('pair',p is not None and order[p]==truth,n))
        p,n,_=play(name,truth,[b],calls);r.append(('alone wrong',p is None,n))
        if len(keep)>1 and len(sys.argv)<4:
            b2=g.choice([x for x in keep if x!=b]);p,n,ag=play(name,truth,[b,b2],calls);r.append(('two wrong',p is None,n))
    if len(sys.argv)<4:p,n,_=play(name,truth,[truth],calls);r.append(('alone right',p==0,n))
    return i,r
def start(k):global KEEP;KEEP=k
def prep(i):
    n,s,c=F[i];return n,table(n,ast.unparse(ast.parse(s)),bugs(s),c)
if __name__=='__main__':
    part=sys.argv[1] if len(sys.argv)>1 else 'tune'
    if len(sys.argv)>2:w.WEIGHT=float(sys.argv[2])
    idx=[i for i in range(len(F)) if i%2==(part!='tune')]
    from pathlib import Path
    cache=Path(__file__).with_name('bugs-'+part+'.json')
    if cache.exists():K=json.loads(cache.read_text())
    else:
        with Pool(4) as p:K=dict(p.map(prep,idx,1))
        cache.write_text(json.dumps(K))
    with Pool(4,start,(K,)) as p:R=p.map(job,[(i,s) for i in idx for s in ((1,2) if part=='tune' else (101,102))],1)
    print(part,'bugs that pass the visible test:',sum(map(len,K.values())))
    for kind in ('pair','two wrong','alone wrong','alone right'):
        x=[q for _,r in R for q in r if q[0]==kind]
        if x:print(f'{kind:12} right decision {100*sum(q[1] for q in x)/len(x):5.1f}%  of {len(x)}, questions {sum(q[2] for q in x)/len(x):.2f}')
