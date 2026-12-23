"""671B planning with a made-up layout. No weights are read."""
from tests.support import *
import deep,gpu671

G=1024**3
def hw(ram,free,vram=0):return dict(ram=ram,free=free,available=vram,vram=vram,threads=4,gpu='x',disk=999,util=0,load=0,cpu='')

class Plan(Case):
    def setUp(self):
        super().setUp()
        blocks={i:int(8.4*G/62) for i in range(-1,62)}
        groups={(('q',175900000000//(58*256)),):58}
        p=mock.patch.object(deep,'layout',lambda:(blocks,groups,671e9));p.start();self.addCleanup(p.stop)
        q=mock.patch.object(e,'reserve_ram',lambda total=None:.38);q.start();self.addCleanup(q.stop)
    def plan(self,h,**opts):
        with mock.patch.dict(e.cfg['deepseek'],opts):return deep.plan(h)
    def test_minimum_machine_plans_without_gpu(self):
        s=self.plan(hw(3.8,2.4))
        self.assertEqual((s['layers'],s['cache'],s['micro'],s['batch']),(0,0,8,32))
        self.assertTrue(s['warnings'])
    def test_wide_prompt_batch(self):
        s=self.plan(hw(64,50,12000),microbatch=512)
        self.assertEqual((s['micro'],s['batch']),(512,512))
        narrow=self.plan(hw(64,50,12000))
        self.assertLessEqual(s['cache'],narrow['cache'])
        self.assertEqual(self.plan(hw(64,50),microbatch=1024,context=512)['micro'],512)
        for bad in (0,48,2048):
            with self.assertRaises(ValueError):self.plan(hw(64,50),microbatch=bad)
    def test_peer_rejects_wide_batches(self):
        s=dict(overrides=[],direct=True,ram_cache=0,cache=0,micro=512,trace=False)
        with mock.patch.dict(e.cfg,peer='draft'),self.assertRaisesRegex(ValueError,'2–32'):deep.configure(s,[],{})
    def test_wide_batch_steps_down_after_cuda_oom(self):
        starts=[]
        def start(s):
            starts.append((s['micro'],s['batch']))
            if len(starts)==1:raise RuntimeError('load failed')
        with mock.patch.object(e,'nvidia_uuid','GPU-1',create=True),mock.patch.object(gpu671,'sample',lambda u:[12000]*3),\
             mock.patch.object(gpu671,'recent_oom',lambda *a:True),mock.patch.object(e,'hardware',lambda:hw(64,50)),\
             mock.patch.object(e,'start',start),mock.patch.object(e.cancel,'wait',lambda t:False),\
             mock.patch.dict(e.cfg['deepseek'],microbatch=512):
            gpu671.launch(e,deep,'stream','Balanced')
        self.assertEqual(starts,[(512,512),(128,128)])

class Gate(Case):
    """engine.start must reach process launch for the 671B on a small machine, and refuse when memory is gone."""
    def begin(self,free):
        self.model('deepseek',b'm');(e.MODELS/'tiny.gguf').write_bytes(b'm')
        exe=self.dir/'bin/llama-server';exe.parent.mkdir(exist_ok=True);exe.touch()
        s=dict(name='deepseek',layers=0,ctx=512,threads=1,batch=32,micro=8,kv='f16',flash='auto',cache=0,temp=0)
        def popen(*a,**k):raise RuntimeError('captured')
        with mock.patch.object(e,'hardware',lambda:hw(3.8,free)),mock.patch.object(e,'runtime',lambda c:exe),\
             mock.patch.object(deep,'configure',lambda *a:None),mock.patch('subprocess.Popen',popen):e.start(s)
    def test_starts_at_minimum(self):
        with self.assertRaisesRegex(RuntimeError,'captured'):self.begin(2.4)
    def test_refuses_without_headroom(self):
        with self.assertRaises(MemoryError):self.begin(1.2)
