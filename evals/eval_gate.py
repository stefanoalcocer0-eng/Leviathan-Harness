"""Do planted bugs that survive the project's tests predict a wrong accepted edit? Real code, no model.
Suites are 1 to 8 random inputs with right answers. Only edits that pass the suite count, as in Council."""
import sys,ast,random
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)));part=sys.argv[1];sys.argv=['x']
import eval_witness as v,witness as w
from multiprocessing import Pool
def job(a):
    n,src,calls,new,right=a;env={};exec(src,env)
    s=w.Comparison({},[{'m.py':new,'test_m.py':v.tests(n,src,calls)}],'Fix '+n)
    if not getattr(s,'usable',None):return []
    def true(i):
        try:return w.canon(env[n](*ast.literal_eval(s.calls[i][2])))
        except Exception as x:return '!'+type(x).__name__
    T=[true(i) for i in range(len(s.calls))];ok=[i for i in s.usable if T[i]!='?'];out=s.out[0]
    if not ok or (not right and all(out[i]==T[i] for i in ok)):return []
    g=random.Random(n+new);rows=[];real=[x for x in s.mutant if any(x[i]!=out[i] for i in s.usable)]
    for size in (1,2,4,8):
        for _ in range(12):
            suite=g.sample(ok,min(size,len(ok)))
            if any(out[i]!=T[i] for i in suite):continue
            m=g.sample(s.mutant,min(8,len(s.mutant)))
            q=g.sample(real,min(8,len(real)))
            rows.append((right,size,sum(all(r[i]==T[i] for i in suite) for r in m),len(m),n,sum(all(r[i]==T[i] for i in suite) for r in q),len(q)))
    return rows
if __name__=='__main__':
    J=[];g=random.Random(part)
    for n,s,c in v.F[part!='tune'::2]:
        src=ast.unparse(ast.parse(s));B=v.bugs(src)
        J+=[(n,src,c,b,False) for b in g.sample(B,min(9,len(B)))]+[(n,src,c,src,True)]
    with Pool(4) as p:R=[r for x in p.map(job,J,1) for r in x]
    print(part,'accepted wrong',sum(not r[0] for r in R),'accepted right',sum(r[0] for r in R))
    for size in (1,2,4,8,None):
        q=[r for r in R if size in (None,r[1])]
        print('tests',size or 'all',*(f'| {k}+ of 8 survive: wrong sent {100*sum(r[2]>=k for r in q if not r[0])/max(1,sum(not r[0] for r in q)):.0f}% right sent {100*sum(r[2]>=k for r in q if r[0])/max(1,sum(r[0] for r in q)):.0f}%' for k in (1,2,3,4)))
    f=lambda r:r[2]>=2 or r[3]<4
    for name,rule in (('2+ survive',lambda r:r[2]>=2),('2+ survive or under 4 planted',f),*((f'only bugs that change results: {k}+ survive or under {m} planted',lambda r,k=k,m=m:r[5]>=k or r[6]<m) for k in (1,2,3) for m in (3,4))):
        print(f'{name}: wrong sent {100*sum(rule(r) for r in R if not r[0])/sum(not r[0] for r in R):.1f}% right sent {100*sum(rule(r) for r in R if r[0])/sum(r[0] for r in R):.1f}%')
