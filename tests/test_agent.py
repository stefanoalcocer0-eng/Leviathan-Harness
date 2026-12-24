"""The Qwen 27B pair and the tool agent. Replies are scripted; no model or graphics card is used."""
import contextlib,json,os,time,unittest
from unittest import mock
from tests import support
import agent,council,engine as e,forge,measure,studio as st

CARD=dict(ram=32,free=24,gpu='NVIDIA GeForce RTX 4070 Ti',vram=12282,available=11300,util=0,disk=200,threads=8,cpu='x',load=0)
def card(**k):return mock.patch.object(e,'hardware',lambda:dict(CARD,**k))
def call(name,**args):return dict(name=name,args=args)

class Pair(support.Case):
    def test_both_are_pinned_and_fit_a_12_gb_card_whole(self):
        with card():
            names=e.tuned(e.hardware())
            self.assertEqual(names,['qwen27-fast','qwen27-sharp'])
            for k in names:
                s=e.settings(k,'Balanced')
                self.assertGreaterEqual(s['ctx'],16384)
                self.assertLess(e.catalog[k]['size']/2**20+e.SCRATCH+e.SPARE+64*.55*s['ctx']/1024,11300)
                self.assertRegex(e.catalog[k]['revision'],'^[0-9a-f]{40}$')
                self.assertRegex(e.catalog[k]['files'][0]['lfs']['sha256'],'^[0-9a-f]{64}$')
    def test_only_suitable_computers_get_them(self):
        for bad in (dict(vram=8192),dict(vram=0),dict(ram=8)):
            with card(**bad):self.assertEqual(forge.missing(),[])
        with card(disk=12):self.assertEqual(forge.missing(),['qwen27-fast'])
        with card(),mock.patch.dict(e.cfg,qwen27=False):self.assertEqual(forge.missing(),[])
    def test_auto_picks_fast_or_sharp_by_style(self):
        for k in ('qwen27-fast','qwen27-sharp'):self.model(k,b'x',k+'.gguf').write_bytes(b'x')
        with card():
            self.assertEqual(e.select('Balanced',True),'qwen27-fast')
            self.assertEqual(e.select('Intelligence',True),'qwen27-sharp')
    def test_first_start_waits_only_when_nothing_else_answers(self):
        got=[]
        with card(),mock.patch.object(e,'download',got.append),mock.patch('builtins.print'):
            with mock.patch.object(forge.threading,'Thread') as t:
                forge.bring(lambda:False)
                self.assertEqual(got,['qwen27-fast']);self.assertEqual(t.call_args[1]['args'],(['qwen27-sharp'],))
                forge.bring(lambda:True)
                self.assertEqual(got,['qwen27-fast'])
    def test_background_failure_is_reported_not_raised(self):
        said=[]
        with mock.patch.object(e,'download',mock.Mock(side_effect=OSError('offline'))),mock.patch.object(e,'message',said.append),mock.patch.object(forge.logging,'exception'):forge.fetch_rest(['a'])
        self.assertIn('offline',said[0])
    def test_draft_options_only_for_models_with_a_head(self):
        self.assertIn('mtp-off',measure.options('qwen27-fast'))
        self.assertIs(measure.options('tern27-q2_0'),measure.VARIANTS)
        self.assertEqual(council.family('qwen27-sharp'),'general')

class Agent(support.Case):
    def setUp(self):
        super().setUp()
        p=mock.patch.object(st,'projects',self.dir/'projects');p.start();self.addCleanup(p.stop)
        (self.dir/'projects/demo').mkdir(parents=True)
        self.root=self.dir/'projects/demo'
        (self.root/'calc.py').write_text('def add(a,b):\n    return a-b\n')
        (self.root/'test_calc.py').write_text('import unittest,calc\nclass T(unittest.TestCase):\n    def test_add(self):self.assertEqual(calc.add(2,3),5)\n')
        for x in (mock.patch.object(e,'active',dict(name='qwen27-fast',ctx=16384,temp=.7,tools=True,think=False)),mock.patch.object(st,'sandbox',self.box)):x.start();self.addCleanup(x.stop)
        e.cancel.clear();self.addCleanup(e.cancel.clear)
        self.sent=[];self.bodies=[];self.fail=None
    def box(self,files,cmd,*a):
        if self.fail:raise self.fail
        return support.localbox(files,cmd)
    def play(self,*turns):
        turns=iter(turns)
        @contextlib.contextmanager
        def reply(body,key,stop):
            self.bodies.append(json.loads(json.dumps(body)))
            t=next(turns);rows=[]
            if isinstance(t,str):rows=[dict(content=t)]
            else:
                for i,c in enumerate(t):
                    raw=json.dumps(c['args'])
                    rows+=[dict(tool_calls=[dict(index=i,id=f'c{i}',function=dict(name=c['name'],arguments=raw[:3]))]),dict(tool_calls=[dict(index=i,function=dict(arguments=raw[3:]))])]
            yield [b'data: '+json.dumps(dict(choices=[dict(delta=r)])).encode()+b'\n' for r in rows]+[b'data: [DONE]\n']
        with mock.patch.object(e.streaming,'completion',reply):return agent.run('demo','Fix add',lambda *a:self.sent.append(a))
    def results(self):return [m['content'] for m in self.bodies[-1]['messages'] if m['role']=='tool']
    def test_reads_edits_tests_and_stages(self):
        before=(self.root/'calc.py').read_text()
        d=self.play([call('read_file',path='calc.py'),call('search',pattern='def add')],[call('edit_file',path='calc.py',old='a-b',new='a+b')],[call('run_tests')],'Fixed.')
        self.assertTrue(d.passed)
        self.assertIn('calc.py:1: def add',self.results()[1])
        stage=[v for k,v in self.sent if k=='stage']
        self.assertEqual(stage[0]['changes'],{'calc.py':'def add(a,b):\n    return a+b\n'})
        self.assertEqual((self.root/'calc.py').read_text(),before)
        self.assertFalse(self.bodies[0]['chat_template_kwargs']['enable_thinking'])
    def test_a_false_claim_of_success_is_checked_and_sent_back(self):
        d=self.play([call('write_file',path='calc.py',text='def add(a,b):\n    return 0\n')],'All tests pass!',[call('edit_file',path='calc.py',old='return 0',new='return a+b')],'Now fixed.')
        self.assertTrue(d.passed)
        self.assertIn('not finished',self.bodies[2]['messages'][-1]['content'])
    def test_never_reports_unchecked_work_as_passed(self):
        self.fail=RuntimeError('Docker unavailable')
        self.play([call('edit_file',path='calc.py',old='a-b',new='a+b')],'Done.')
        self.assertIn('Checks unavailable',self.sent[-1][1]);self.assertNotIn('Checks passed',self.sent[-1][1])
    def test_bad_calls_become_errors_and_leave_everything_alone(self):
        outside=self.dir/'outside.py'
        d=self.play([call('write_file',path='../../outside.py',text='x'),call('write_file',path='/etc/x.py',text='x'),call('write_file',path='test_calc.py',text='x'),
            call('write_file',path='unittest.py',text='x'),call('read_file',path='.env'),call('launch',x='y'),call('edit_file',path='calc.py',old='zzz',new='y'),
            call('write_file',path='k.py',text='api_key="abcdefghijkl"'),call('search',pattern='('),call('read_file',file='calc.py')],'Stopping.')
        self.assertTrue(all(x.startswith('Error') for x in self.results()),self.results())
        self.assertEqual(d.changes(),{});self.assertFalse(outside.exists())
    def test_slow_pattern_is_ended(self):
        d=agent.Desk(self.root,lambda *a:None);d.files['a.txt']='a'*60+'!'
        begin=time.monotonic()
        self.assertIn('too slow',d.call('search',json.dumps(dict(pattern='(a+)+$'))))
        self.assertLess(time.monotonic()-begin,20)
    def test_endless_tool_use_stops(self):
        with mock.patch.object(agent,'STEPS',5):self.play(*[[call('list_files')]]*5)
        self.assertIn('stopped after 5',self.sent[-1][1]);self.assertIn('already made',self.results()[-1])
    def test_window_is_kept(self):
        rows=[dict(role='user',content='task')]+[dict(role='tool',tool_call_id='x',content='y'*5000) for _ in range(9)]
        agent.trim(rows,20000)
        self.assertLessEqual(len(json.dumps(rows)),21000);self.assertEqual(rows[-1]['content'],'y'*5000);self.assertEqual(rows[0]['content'],'task')
if __name__=='__main__':unittest.main()
