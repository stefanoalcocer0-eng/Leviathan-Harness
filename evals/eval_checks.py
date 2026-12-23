"""Sandbox runs and local seconds for one full Council task, no model: scripted replies, two models, an owner who answers right."""
import sys,time,json,tempfile
from pathlib import Path
sys.path.insert(0,sys.argv[1] if len(sys.argv)>1 else str(Path(__file__).resolve().parents[1]))
from unittest import mock
import engine as e
e.STATE=Path(tempfile.mkdtemp());root=e.STATE/'projects/p';root.mkdir(parents=True)
import council as c,studio as st
from tests.support import localbox
st.projects=e.STATE/'projects'
OLD='def total(v,limit):\n    s=0\n    for x in v:\n        s+=x\n    return s\n\ndef grade(x):\n    return "F"\n'
NEW='def total(v,limit):\n    s=0\n    for x in v:\n        if x>0:\n            s+=x\n    if s>limit:\n        return limit\n    return s\n\ndef grade(x):\n    if x>=90:\n        return "A"\n    if x>=80:\n        return "B"\n    return "F"\n'
T='import unittest,m\nclass T(unittest.TestCase):\n    def test_a(self):self.assertEqual(m.total([1,2],9),3)\n    def test_b(self):self.assertEqual(m.grade(95),"A")\n'+''.join(f'    def test_x{i}(self):self.assertEqual(m.total([{i}],99),{i})\n' for i in range(1,6))
(root/'m.py').write_text(OLD);(root/'test_m.py').write_text(T)
WRONG=NEW.replace('x>=80','x>80')
calls=[]
def box(files,cmd,*a,**k):
    calls.append(cmd);return localbox(files,cmd) if '-V' not in cmd else (0,'')
def start(n):e.active=dict(name=n,ctx=4096,temp=0)
def gen(m,emit,limit=None,seed=0,sections=None):return json.dumps({'m.py':NEW if e.active['name']=='b' else WRONG}),{}
def owner(q,read):
    f={};exec(NEW,f);v=eval(q['call'],f);w='returns '+repr(v);return ('pick',q['options'].index(w)) if w in q['options'] else None
said=[]
with mock.patch.object(st,'sandbox',box),mock.patch.object(c,'roster',lambda h:['a','b']),mock.patch.object(c,'start',start),mock.patch.object(e,'generate',gen),mock.patch.object(e,'hardware',lambda:{}),mock.patch.object(e,'ready',lambda n:False),mock.patch.dict(e.cfg,test_command='python -m unittest discover -v'):
    t=time.time();won=c.run('p','Cap total and add grade',lambda k,v:said.append((k,v)),None,owner);t=time.time()-t
print(won,'containers',len(calls),f'{t:.1f} s local');print(next(v for k,v in said if k=='text')[:900])
