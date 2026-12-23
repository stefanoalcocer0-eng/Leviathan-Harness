from tests.support import *
import measure as m

def rows(times,text='a',tokens=100):return {(0,i,0):dict(seconds=t,tokens=tokens,text=text,draft_n=5) for i,t in enumerate(times)}
class Decide(Case):
    base=[1.0,1.1,.9,1.0,1.05,.95]
    def test_clear_gain_accepted(self):
        r=m.decide(rows(self.base),rows([t*.6 for t in self.base]),True)
        self.assertTrue(r['accepted'])
        self.assertAlmostEqual(r['speedup'],1.667,2)
    def test_rejections(self):
        c=rows(self.base)
        self.assertFalse(m.decide(c,rows(self.base),True)['accepted'])
        self.assertIn('differ',m.decide(c,rows([.5]*6,'b'),True)['reason'])
        self.assertIn('incomplete',m.decide(c,rows([.5]*5),True)['reason'])
        self.assertIn('slower',m.decide(c,rows([.2,.2,.2,.2,.2,1.4]),True)['reason'])
        self.assertIn('quality',m.decide(c,rows([.5]*6,'b'),False)['reason'])
    def test_shorter_answers_are_not_a_speedup(self):
        self.assertFalse(m.decide(rows(self.base),rows([t/2 for t in self.base],tokens=50),False)['accepted'])
        self.assertIn('no reliable',m.decide(rows(self.base),rows([t/2 for t in self.base],tokens=50),False)['reason'])
    def test_noise_rarely_passes(self):
        import random
        rng=random.Random(3)
        n=lambda:rows([rng.lognormvariate(0,.05) for _ in range(12)])
        self.assertLess(sum(m.decide(n(),n(),True)['accepted'] for _ in range(100)),10)

class Run(Case):
    def test_holdout_overrides_tuning(self):
        base=dict(name='helper-coder',threads=4,kv='q8_0')
        def fake(b,name,prompts,*a):
            good=name=='draft-map-k-4' and prompts is m.TUNE
            return dict(accepted=good,reason='x',time_ratio=.5,speedup=2)
        with mock.patch.object(e,'settings',lambda *a:dict(base)),mock.patch.object(m,'compare',fake) as _:
            doc=m.run('helper-coder')
            self.assertIsNone(doc['winner'])
            self.assertEqual(m.apply(base),base)
        with mock.patch.object(e,'settings',lambda *a:dict(base,threads=8)),mock.patch.object(m,'compare',lambda b,n,*a:dict(accepted=n=='draft-map-k-4',reason='x',time_ratio=.5,speedup=2)):
            m.run('helper-coder')
            self.assertIn('ngram-map-k',m.apply(dict(base,threads=8))['extra'])
            self.assertEqual(m.apply(base),base) # Different settings were not measured.
