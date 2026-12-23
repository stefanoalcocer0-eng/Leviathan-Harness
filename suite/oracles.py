# Kept out of all model prompts. Executed only in the disposable grader.
checks={
'intervals':'''a=[(7,8),(2,4),(1,2),(5,6),(1,3)]
b=a.copy()
assert merge(a)==[(1,4),(5,6),(7,8)] and a==b and merge([])==[]
try: merge([(9,8)])
except ValueError: pass
else: raise AssertionError
''',
'scheduler':'''assert schedule(dict(a=[],b=[],c=['a'],d=['c','b']),['a'])==['a','c','d']
assert schedule(dict(z=[],a=[],b=['a']),['a','z'])==['a','b','z']
try:schedule(dict(a=['b'],b=['a'],c=[]),['c'])
except ValueError:pass
else:raise AssertionError
assert schedule({str(i):[str(i-1)] if i else [] for i in range(10000)},['0'])==list(map(str,range(10000)))
''',
'migration':'''import sqlite3
d=sqlite3.connect(':memory:')
d.executescript('create table jobs(id INTEGER PRIMARY KEY); insert into jobs values (9);')
for i in [1,1,0,0,1]:
 migrate(d,i)
 assert d.execute('select * from jobs').fetchall()==([(9,0)] if i else [(9,)])
 assert d.execute('pragma user_version').fetchone()[0]==i
try:migrate(d,7)
except ValueError:pass
else:raise AssertionError
''',
'performance':'''import random,time
r=random.Random(45)
for n in range(50):
 a=[r.randrange(-6,7) for _ in range(n)]
 assert pairs(a,1)==sum(x+y==1 for i,x in enumerate(a) for y in a[i+1:])
t=time.monotonic()
assert pairs([5]*100000,10)==4999950000 and time.monotonic()-t<2
''',
'concurrency':'''import concurrent.futures
a,b=Counter(),Counter()
with concurrent.futures.ThreadPoolExecutor(10) as p:list(p.map(lambda _:a.add(),range(500)))
assert (a.value,b.value)==(500,0)
''',
'queue':'''import concurrent.futures
a=Queue('q.db')
a.push('alpha')
with concurrent.futures.ThreadPoolExecutor(4) as p:r=list(p.map(lambda _:Queue('q.db').take(0),range(4)))
assert r.count(None)==3
job=next(x for x in r if x)
assert job[1]=='alpha' and a.take(9)==None and a.take(10)==job
a.ack(job[0])
assert Queue('q.db').take(21)==None
''',
'app':'''import io,json,os
from wsgiref.util import setup_testing_defaults
def call(path='/',body=None):
 d={}
 setup_testing_defaults(d)
 s=[]
 data=json.dumps(body).encode()
 d.update(PATH_INFO=path,REQUEST_METHOD='POST' if body else 'GET',CONTENT_TYPE='application/json',CONTENT_LENGTH=str(len(data)))
 d['wsgi.input']=io.BytesIO(data)
 out=b''.join(app(d,lambda status,headers:s.append(int(status.split()[0]))))
 return s[0],out
assert b'<form' in call()[1].lower()
assert call('/items',{'name':' '})[0]==400
assert call('/items',{'name':'one'})[0]==201
assert json.loads(call('/items')[1])==['one'] and os.path.exists('items.db') and os.path.isfile('test_app.py')
''',
'repository':'''import pricing,report
assert pricing.gross(3)==3 and pricing.net(10)==8
assert net_total([5,10])==12 and report.render([5,10])=='12.00 USD'
''',
'sequence':'''x=Ledger()
assert x.get('a')==0
x.add('a',2)
x.add('a',-1)
assert x.get('a')==1
'''}
