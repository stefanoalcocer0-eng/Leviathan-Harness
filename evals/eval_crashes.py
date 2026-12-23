"""False alarms: correct rewrites of the evaluation functions with different style. Alarms on wrong edits: planted bugs."""
import sys,ast
sys.argv=['x'];sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import eval_witness as v, witness as w, json
from multiprocessing import Pool
ALT={ # equally correct, written differently, same normal behaviour
'clamp':'def clamp(x,low,high):\n    y=x if x<high else high\n    return y if y>low else low\n',
'dedupe':'def dedupe(v):\n    return list(dict.fromkeys(v))\n','rotate':'def rotate(v,k):\n    n=len(v)\n    return [v[(i+k)%n] for i in range(n)]\n',
'title':"def title(s):\n    return ' '.join(x.capitalize() for x in s.split())\n",'count_vowels':"def count_vowels(s):\n    return sum(s.lower().count(c) for c in 'aeiou')\n",
'leap':'def leap(y):\n    return y%4==0 and (y%100!=0 or y%400==0)\n','gcd':'import math\ndef gcd(a,b):\n    return math.gcd(a,b)\n',
'merge':'def merge(a,b):\n    return sorted(a+b)\n','discount':'def discount(price,qty):\n    rate=.9 if qty>=10 else .95 if qty>=5 else 1\n    return price*qty*rate\n',
'grade':"def grade(x):\n    for limit,g in ((90,'A'),(80,'B'),(70,'C')):\n        if x>=limit:return g\n    return 'F'\n",
'palindrome':'def palindrome(s):\n    t="".join(filter(str.isalnum,s)).lower()\n    return all(t[i]==t[-1-i] for i in range(len(t)//2))\n',
'median':'import statistics\ndef median(v):\n    return statistics.median(v)\n','fib':'def fib(n):\n    v=[0,1]\n    while len(v)<=n:v.append(v[-1]+v[-2])\n    return v[n]\n',
'second_max':'def second_max(v):\n    u=set(v)\n    if len(u)<2:return None\n    u.remove(max(u))\n    return max(u)\n','digits':'def digits(n):\n    return sum(map(int,str(abs(n))))\n',
'overlap':'def overlap(a,b,c,d):\n    lo=max(a,c)\n    hi=min(b,d)\n    return hi-lo if hi>lo else 0\n','chunk':"def chunk(v,n):\n    if n<1:raise ValueError('n')\n    out=[]\n    while v:\n        out.append(v[:n])\n        v=v[n:]\n    return out\n",
'roman':"def roman(n):\n    s=''\n    for v,k in ((10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')):\n        s+=k*(n//v)\n        n%=v\n    return s\n",
'is_prime':'def is_prime(n):\n    return n>1 and all(n%i for i in range(2,int(n**.5)+1))\n','truncate':"def truncate(s,n):\n    return s if len(s)<=n else s[:n] if n<3 else s[:n-3]+'...'\n"}
def go(a):
    n,src,calls,new=a;r=w.crashes({'m.py':src,'test_m.py':v.tests(n,src,calls)},{'m.py':new},'Tidy '+n);return n,r
if __name__=='__main__':
    F={n:(ast.unparse(ast.parse(s)),c) for n,s,c in v.F}
    with Pool(2) as p:
        R=p.map(go,[(n,*F[n],x) for n,x in ALT.items()],1)
        print('correct rewrites flagged',sum(bool(r) for _,r in R),'of',len(R),[r for r in R if r[1]])
        K=json.loads(open(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'bugs-tune.json')).read()) if __import__('os').path.exists(__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'bugs-tune.json')) else dict(p.map(v.prep,range(0,24,2),1))
        R=p.map(go,[(n,*F[n],b) for n in K for b in K[n]],1);print('planted bugs flagged',sum(bool(r) for _,r in R),'of',len(R))
