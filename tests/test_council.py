"""Council control flow with scripted models and a scripted sandbox. No inference."""
import json
from tests.support import *
import council as c, studio as st

GOOD=json.dumps({'solution.py':'def f():return 1\n','test_f.py':'import unittest\n'})
def bad(n):return json.dumps({'solution.py':f'def f():return {n+5}\n'})
class Council(Case):
    def setUp(self):
        super().setUp()
        self.loads=[];self.asks=[];self.boxes=0;self.logs=[]
        self.script={}
        hw=dict(ram=3.8,free=2.4,available=0,vram=0,threads=4,gpu='',disk=9,util=0,load=0,cpu='')
        self.ready={'coder1.5-q4_k_m','r1mini-q4_k_m','qwen35-2b-q4_k_m'}
        def start(s):self.loads.append(s['name']);e.active=dict(s)
        def generate(messages,emit,limit=None,seed=42,sections=None):
            name=e.active['name'];self.asks.append((name,messages[-1]['content']))
            replies=self.script[name]
            r=replies.pop(0) if len(replies)>1 else replies[0]
            if isinstance(r,Exception):raise r
            return r,{}
        def sandbox(files,cmd,*a):
            if not files:return 0,'Python'
            self.boxes+=1
            ok=files.get('solution.py')=='def f():return 1\n'
            return (0,'Ran 1 test in 0s\nOK') if ok else (1,'Ran 1 test in 0s\nFAILED marker-%d'%self.boxes)
        old=e.active;self.addCleanup(lambda:setattr(e,'active',old))
        for p in (mock.patch.object(e,'start',start),mock.patch.object(e,'generate',generate),mock.patch.object(st,'sandbox',sandbox),
                  mock.patch.object(e,'hardware',lambda:hw),mock.patch.object(e,'ready',lambda n:n in self.ready),
                  mock.patch.object(st,'projects',self.dir/'state')):
            p.start();self.addCleanup(p.stop)
        self.root=self.dir/'p';self.root.mkdir()
    def solve(self,large=None):return c.solve(self.root,{},'make f',lambda *a:self.logs.append(a),large)
    def deep(self):self.loads.append('deepseek');e.active=dict(name='deepseek',ctx=2048,temp=.6)

    def test_first_pass_stops(self):
        for n in self.ready:self.script[n]=[GOOD]
        winner,changes,_=c.solve(self.root,{'test_old.py':'x=1\n'},'make f',lambda *a:None)
        self.assertEqual((len(self.loads),self.boxes),(1,1))
        self.assertIn('solution.py',changes)
    def test_failure_is_passed_on_and_every_family_tried(self):
        order=c.roster(e.hardware())
        self.assertEqual(len({c.family(n) for n in order}),3)
        self.script={order[0]:[bad(1),bad(2)],order[1]:[bad(3),bad(4)],order[2]:[GOOD]}
        winner,*_=self.solve()
        self.assertEqual((winner,self.loads),(order[2],order))
        self.assertIn('marker-4',self.asks[-1][1])
    def test_duplicate_edit_not_retested(self):
        for n in self.ready:self.script[n]=[bad(1)]
        winner,_,_=self.solve()
        self.assertIsNone(winner)
        self.assertEqual(self.boxes,1)
    def test_large_model_patches_then_rewrites(self):
        for n in self.ready:self.script[n]=[bad(1)]
        self.ready.add('deepseek')
        patch=json.dumps({'solution.py':[{'old':'return 6','new':'return 1'}]})
        self.script['deepseek']=[patch]
        winner,changes,_=self.solve(self.deep)
        self.assertIn('corrected by the 671B',winner)
        self.assertEqual(changes['solution.py'],'def f():return 1\n')
        self.assertIn('return 6',self.asks[-1][1])
        self.script['deepseek']=['junk',GOOD]
        self.assertIsNone(self.solve(self.deep)[0])
        self.script['deepseek']=['junk',GOOD]
        with mock.patch.dict(e.cfg,council_full_edit=True):self.assertEqual(self.solve(self.deep)[0],'671B')
    def test_large_model_answers_when_no_draft_exists(self):
        for n in self.ready:self.script[n]=['junk']
        self.ready.add('deepseek');self.script['deepseek']=[GOOD]
        self.assertEqual(self.solve(self.deep)[0],'671B')
    def test_single_member_gets_more_tries_only_with_project_tests(self):
        self.ready={'coder1.5-q4_k_m'}
        self.script['coder1.5-q4_k_m']=[bad(i) for i in range(9)]
        self.solve();self.assertEqual(self.boxes,2)
        self.boxes=0;self.script['coder1.5-q4_k_m']=[bad(i) for i in range(9)]
        c.solve(self.root,{'test_old.py':'x=1\n'},'make f',lambda *a:None);self.assertEqual(self.boxes,4)
    def test_endless_loop_is_a_failed_try(self):
        for n in self.ready:self.script[n]=[bad(1),GOOD]
        real=st.sandbox
        def box(files,*a):
            if 'return 6' in files.get('solution.py',''):raise TimeoutError('Sandbox timed out')
            return real(files,*a)
        with mock.patch.object(st,'sandbox',box):self.assertTrue(self.solve()[0])
        self.assertIn('endless loop',self.asks[-1][1])
    def test_own_edit_shown_to_its_author_only(self):
        order=c.roster(e.hardware())
        self.script={order[0]:[bad(1),bad(2)],order[1]:[GOOD],order[2]:[GOOD]}
        self.solve()
        self.assertIn('return 6',self.asks[1][1])
        self.assertNotIn('return 7',self.asks[2][1])
        self.assertIn('marker-2',self.asks[2][1])
    def test_empty_reply_and_invalid_edit_continue(self):
        order=c.roster(e.hardware())
        self.script={order[0]:[ValueError('No final answer.')],order[1]:['not json'],order[2]:['<think>x</think>'+GOOD]}
        self.assertEqual(self.solve()[0],order[2])
    def test_history_reorders(self):
        order=c.roster(e.hardware())
        for _ in range(6):
            c.note(model=order[-1],solved=True,seconds=5);c.note(model=order[0],solved=False,seconds=90)
        now=c.roster(e.hardware())
        self.assertEqual((now[0],now[-1]),(order[-1],order[0]))
    def test_model_written_tests_are_labelled(self):
        for n in self.ready:self.script[n]=[GOOD]
        c.run('demo','make f',lambda *a:self.logs.append(a))
        self.assertTrue(any('unverified' in str(x) for x in self.logs))

class Packet(unittest.TestCase):
    def test_real_unittest_output(self):
        import subprocess,tempfile
        with tempfile.TemporaryDirectory() as d:
            Path(d,'test_x.py').write_text('import unittest\nclass T(unittest.TestCase):\n    def test_a(self):self.assertEqual(1,2)\n    def test_b(self):{}["k"]\n')
            out=subprocess.run([sys.executable,'-m','unittest','-v'],cwd=d,capture_output=True,text=True).stderr
        got=c.packet(out)
        self.assertRegex(got,'test_[ab]');self.assertIn('test_x.py:',got);self.assertRegex(got,'AssertionError: 1 != 2|KeyError')
        self.assertLessEqual(len(got),500)
        self.assertEqual(c.failures(out),2)
        self.assertEqual(c.failures('SyntaxError: bad'),999)

class Budget(Case):
    def test_thinking_leaves_room_for_the_edit(self):
        got=[]
        with mock.patch.object(e,'start',got.append):c.start('r1mini-q4_k_m')
        s=got[0];spent=s['extra'][s['extra'].index('--reasoning-budget')+1]
        self.assertLessEqual(spent*4,min(e.cfg['max_tokens'],s['ctx']//2)*1.34)

class Roster(Case):
    def pick(self,ram,free,vram=0):
        with mock.patch.object(e,'ready',lambda n:True):return c.roster(dict(ram=ram,free=free,available=vram))
    def test_rosters_prefer_less_compressed_files(self):
        self.assertEqual(self.pick(4,2.8),['qwen35-4b-iq3_xxs','coder3-q4_k_m','r1mini-q4_k_m'])
        for m in ((16,12.5),(32,28),(16,12.5,11264)):
            names=self.pick(*m)
            self.assertIn('r1small-q4_k_m',names)
            self.assertFalse([n for n in names if 'iq1' in n or 'iq2' in n or n.startswith('tern')])
        self.assertEqual([n[:5] for n in self.pick(32,28) if c.family(n)=='general'],['oss20'])
    def test_strongest_first(self):
        for m in ((4,2.8),(8,5.5),(16,12.5),(32,28)):
            s=[c.strength(n)[0] for n in self.pick(*m)]
            self.assertEqual(s,sorted(s,reverse=True))

class Scaling(Case):
    def pick(self,ram,free,vram=0):
        hw=dict(ram=ram,free=free,available=vram,vram=vram,threads=4,disk=500)
        with mock.patch.object(e,'hardware',lambda:hw),mock.patch.object(e,'ready',lambda n:False):
            name=e.select()
            return name,e.footprint(name,2048),e.settings(name,'Balanced')
    def test_minimum_machine_gets_a_model_that_fits(self):
        for free in (2.0,2.4,2.8):
            name,need,s=self.pick(3.8,free)
            self.assertLess(need,free)
            self.assertFalse(e.catalog[name].get('trial'))
            self.assertLessEqual(e.footprint(name,s['ctx']),free-e.reserve_ram(3.8))
    def test_more_memory_gives_a_larger_model(self):
        sizes=[e.catalog[self.pick(*m)[0]]['params'] for m in ((3.8,2.4),(7.7,5.5),(15.6,12),(31,27),(31,27,12282))]
        self.assertEqual(sizes,sorted(sizes))
        self.assertGreater(sizes[-1],sizes[0]*5)
    def test_large_machines_keep_config_reserve(self):
        self.assertEqual([e.reserve_ram(x) for x in (12,16,64)],[e.cfg['reserve_ram_gib']]*3)
        self.assertLess(e.reserve_ram(3.8),.5)
