"""Do suggested tests catch later bugs? Real code, no model.
Right code, suites of 1 to 8 random right examples. Add up to 3 examples and count bugs that passed before and fail now.
Bugs Council itself plants are left out of the count. Also: for a wrong edit, is one of the suggestions a wrong result?"""
import sys,ast,random
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)));part=sys.argv[1];sys.argv=['x']
import eval_witness as v,witness as w
from multiprocessing import Pool
def norm(t):return ast.unparse(ast.parse(t))
def greedy(s,out,left,ok,k=3,tie=True):
    left=set(left);g=[]
    while left and len(g)<k:
        i=max((i for i in ok if i not in g),key=lambda i:(sum(s.mutant[m][i]!=out[i] for m in left),out[i][0]!='!',-len(s.calls[i][2])),default=None)
        hit={m for m in left if i is not None and s.mutant[m][i]!=out[i]}
        if not hit:break
        g.append(i);left-=hit
    return g
def job(a):
    n,src,calls,B=a;env={};exec(src,env)
    trees=[{'m.py':x,'test_m.py':v.tests(n,src,calls)} for x in [src]+B]
    s=w.Comparison({},[trees[0]],n)
    if not getattr(s,'usable',None):return []
    keep=w.mutants;w.mutants=lambda *a,**k:[]
    try:b=w.Comparison({},trees,n)
    finally:w.mutants=keep
    if b.calls!=s.calls:return []
    out=s.out[0];ok=s.usable;own={norm(m) for _,m in s.planted};g=random.Random(n);rows=[]
    late=[r for x,r in zip(B,b.out[1:]) if norm(x) not in own and any(r[i]!=out[i] and r[i]!='?' for i in ok)]
    real=[m for m in range(len(s.mutant)) if any(s.mutant[m][i]!=out[i] for i in ok)]
    for size in (1,2,4,8):
        for _ in range(6):
            suite=g.sample(ok,min(size,len(ok)));fails=lambda r,t:any(r[i]!=out[i] and r[i]!='?' for i in t)
            miss=[r for r in late if not fails(r,suite)]
            live=[m for m in g.sample(real,min(12,len(real))) if not fails(s.mutant[m],suite)]
            pick=greedy(s,out,live,ok);rest=[i for i in ok if i not in suite];rnd=g.sample(rest,min(len(pick),len(rest)))
            edge=sorted(rest,key=lambda i:len(s.calls[i][2]))[:len(pick)]
            rows.append((n,size,len(late),len(miss),*(sum(fails(r,t) for r in miss) for t in (pick,rnd,edge)),len(pick)))
    return rows
if __name__=='__main__':
    J=[];g=random.Random(part)
    for n,s,c in v.F[part!='tune'::2]:
        src=norm(s);B=v.bugs(src);J.append((n,src,c,g.sample(B,min(24,len(B)))))
    with Pool(4) as p:R=[r for x in p.map(job,J,1) for r in x]
    for size in (1,2,4,8,None):
        q=[r for r in R if size in (None,r[1])];t=sum(r[2] for r in q);m=sum(r[3] for r in q)
        print(part,'tests',size or 'all',f'bugs missed {100*m/t:.0f}%  after suggestions {100*(m-sum(r[4] for r in q))/t:.0f}%  after random {100*(m-sum(r[5] for r in q))/t:.0f}%  after shortest {100*(m-sum(r[6] for r in q))/t:.0f}%  added {sum(r[7] for r in q)/len(q):.1f}')
