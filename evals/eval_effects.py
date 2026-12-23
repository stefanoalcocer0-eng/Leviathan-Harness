"""Would a before/after list reveal a wrong fix? Real code, no model, an owner who always knows the right result.
Task: old code has bug O. The proposed edit is the right code (false alarm check) or code with another bug W that passes the visible test."""
import sys,ast,random,json,os
sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)));part,extra=sys.argv[1],sys.argv[2:];sys.argv=['x']
import eval_witness as v,witness as w
from multiprocessing import Pool
def picks(s,out,k=3):
    ch=[i for i in s.usable if s.old[i]!='?' and out[i]!=s.old[i]]
    ch.sort(key=lambda i:len(s.calls[i][2]))
    yield 'shortest',ch[:k]
    d=[];seen=set()
    for i in ch:
        if out[i] not in seen:seen.add(out[i]);d.append(i)
    yield 'distinct results',(d+[i for i in ch if i not in d])[:k]
    left=set(range(len(s.mutant)));g=[]
    while len(g)<min(k,len(ch)):
        i=max((i for i in ch if i not in g),key=lambda i:(sum(s.mutant[m][i]!=out[i] for m in left),-len(s.calls[i][2])))
        g.append(i);left-={m for m in left if s.mutant[m][i]!=out[i]}
    yield 'bug exposing',g
    yield 'all changes',ch
    # two changed, plus one unchanged input that best exposes bugs
    same=[i for i in s.usable if out[i]==s.old[i]];left=set(range(len(s.mutant)))-{m for m in range(len(s.mutant)) for i in g[:2] if s.mutant[m][i]!=out[i]}
    yield '2 changed + 1 unchanged',g[:2]+sorted(same,key=lambda i:(-sum(s.mutant[m][i]!=out[i] for m in left),len(s.calls[i][2])))[:1]
def job(a):
    n,src,calls,old,new=a;env={};exec(src,env)
    got=w.telling({'m.py':old,'test_m.py':v.tests(n,src,calls)},{'m.py':new},'Fix '+n)
    def true(s,i):
        try:return w.canon(env[n](*ast.literal_eval(s.calls[i][2])))
        except Exception as x:return '!'+type(x).__name__
    return {'shipped choice':(any(s.out[0][i]!=true(s,i) for s,i in got),len(got))}
if __name__=='__main__':
    F={n:(ast.unparse(ast.parse(s)),c) for n,s,c in v.F};K=json.load(open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),f'bugs-{part}.json'))) if os.path.exists(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),f'bugs-{part}.json')) else dict(Pool(4).map(v.prep,range(part!='tune',24,2),1))
    json.dump(K,open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),f'bugs-{part}.json'),'w'))
    g=random.Random(part);J=[]
    for n,ks in K.items():
        src,c=F[n];B=v.bugs(src)
        for b in ks:
            J.append((n,src,c,g.choice([x for x in B if x!=b]),b))
    with Pool(2) as p:R=[r for r in p.map(job,J,1) if r]
    print(part,'wrong fixes',len(R))
    for m in R[0]:print(f'  {m:24} reveals {100*sum(r[m][0] for r in R)/len(R):5.1f}%  examples shown {sum(r[m][1] for r in R)/len(R):.1f}')
