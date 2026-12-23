"""Comparing candidates by really running small samples."""
import json,threading
from tests.support import *
import combine,council as c,studio as st,witness as w

T='import unittest\nfrom m import clamp\nclass T(unittest.TestCase):\n    def test_a(self):self.assertEqual(clamp(5,0,3),3)\n'
def cand(body):return {'m.py':'def clamp(x,low,high):\n'+body,'test_m.py':T}
RIGHT=cand('    return max(low,min(x,high))\n')
SAME=cand('    y=x if x<high else high\n    return y if y>low else low\n')
WRONG=cand('    return min(x,high)\n')
LONG=cand('    if x<low:\n        return low\n    if x>high:\n        return high\n    return x\n')
LOOSE=cand('    if x>high:\n        return high\n    if x<low-1:\n        return low\n    return x\n')

class Boxed(Case):
    def setUp(self):
        super().setUp()
        p=mock.patch.object(st,'sandbox',localbox);p.start();self.addCleanup(p.stop)

class Compare(Boxed):
    def test_finds_the_disagreement(self):
        s=w.Comparison({},[RIGHT,WRONG,SAME],'write clamp')
        self.assertEqual(sorted(map(sorted,s.groups([0,1,2]))),[[0,2],[1]])
        q=s.ask([0,1,2])
        self.assertEqual(len(q['options']),2);self.assertTrue(q['call'].startswith('clamp('))
        self.assertEqual(q['before'],'')
    def test_old_behaviour_is_shown(self):
        s=w.Comparison({'m.py':WRONG['m.py']},[RIGHT],'fix clamp for low values')
        q=s.ask([0])
        self.assertTrue(q['before'].startswith('returns'))
    def test_unstable_slow_and_opaque_results(self):
        a={'m.py':'import random\ndef f(x):\n    if x==1:\n        while True:pass\n    if x==2:return random.random()\n    if x==0:return object()\n    return {3,1,x}\n','test_m.py':'f(3)\n'}
        s=w.Comparison({},[a],'f')
        got={k[2]:s.out[0][i] for i,k in enumerate(s.calls)}
        self.assertEqual((got['(1,)'],got['(2,)'],got['(0,)'],got['(3,)']),('!timeout','?','?','{1, 3}'))
        self.assertNotIn(got['(2,)'],[s.out[0][i] for i in s.usable])
    def test_changed_arguments_are_seen(self):
        a={'m.py':'def f(v):\n    v.sort()\n','test_m.py':'f([3,1])\n'}
        s=w.Comparison({},[a],'f')
        self.assertIn('@[[1, 3]]'.replace('[[','([').replace(']]','],)'),s.out[0])
    def test_unused_argument_is_mentioned(self):
        self.assertEqual(w.ignored({},WRONG),['clamp never uses low']);self.assertEqual(w.ignored({},RIGHT),[])
    def test_nothing_comparable(self):
        self.assertFalse(getattr(w.Comparison({},[{'m.py':'X=1\n'},{'n.py':'Y=2\n'}],'x'),'usable',None))
        self.assertFalse(getattr(w.Comparison({},[{'m.py':'def f(:\n'}],'x'),'usable',None))
    def test_typed_answers(self):
        self.assertEqual(w.typed(' [1, 2.0] '),'[1, 2.0]')
        self.assertEqual(w.typed('raises ValueError'),'!ValueError')
        self.assertEqual(w.typed('hello',("'x'",)),"'hello'")
        for bad in ('hello','__import__("os").getcwd()',''):
            with self.assertRaises(ValueError):w.typed(bad,('3',))
    def test_confirmed_examples_run_as_tests(self):
        ex=[(('m','clamp','(-1, 0, 3)'),'0'),(('m','clamp','("a", 0, 3)'),'!TypeError')]
        for tree,ok in ((RIGHT,True),(WRONG,False)):
            code,out=localbox({**tree,'test_confirmed_examples.py':w.test_file(ex)},'python -P -m unittest discover -v'.replace('-P ',''))
            self.assertEqual(code==0,ok,out)

class Flow(Boxed):
    def go(self,replies,ask,files={},**cfg):
        self.asked=[];ready=list(replies);active=e.active
        self.addCleanup(lambda:setattr(e,'active',active))
        def start(name):e.active=dict(name=name,ctx=2048,temp=0)
        def generate(messages,emit,limit=None,seed=0,sections=None):
            r=replies[e.active['name']];return json.dumps(r.pop(0) if len(r)>1 else r[0]),{}
        def asker(q,read):self.asked.append(q);return ask(q,read)
        with mock.patch.object(c,'roster',lambda h:ready),mock.patch.object(c,'start',start),mock.patch.object(e,'generate',generate),\
             mock.patch.object(e,'hardware',lambda:{}),mock.patch.object(e,'ready',lambda n:False),mock.patch.dict(e.cfg,test_command='python -m unittest discover -v',**cfg):
            return c.solve(self.dir,files,'write clamp(x,low,high)',lambda *a:None,None,asker if ask else None)
    @staticmethod
    def owner(q,read):
        """Someone who knows the right answer."""
        args=eval(q['call'].replace('clamp',''))
        try:want='returns '+repr(max(args[1],min(args[0],args[2])))
        except TypeError:want='raises TypeError'
        return ('pick',q['options'].index(want)) if want in q['options'] else ('none',None)
    def test_owner_picks_the_right_candidate(self):
        winner,changes,a=self.go({'one':[WRONG],'two':[RIGHT]},self.owner)
        self.assertEqual((winner,changes['m.py']),('two',RIGHT['m.py']))
        self.assertIn('test_confirmed_examples.py',changes)
        self.assertLessEqual(len(self.asked),2);self.assertIn('confirmed',a.note)
    def test_rejection_with_a_typed_value_drives_a_retry(self):
        def owner(q,read):
            args=eval(q['call'].replace('clamp',''));return 'typed',read(str(max(args[1],min(args[0],args[2]))))
        # This one breaks on the boundary the module's own bug list covers.
        wrong=cand('    if x>high:return high\n    return low if x<=low+1 else x\n')
        winner,changes,a=self.go({'one':[wrong,RIGHT]},owner)
        self.assertEqual(changes['m.py'],RIGHT['m.py']);self.assertIn('example',a.note)
    def test_none_of_these_tries_again_without_the_rejected_edit(self):
        wrong=cand('    if x>high:return high\n    return low if x<=low+1 else x\n')
        winner,changes,a=self.go({'one':[wrong,wrong,RIGHT]},self.owner)
        self.assertEqual((winner,changes['m.py']),('one',RIGHT['m.py']))
        self.assertEqual(c.past()['one'][:2],[2,1])
    def test_agreement_is_not_called_verified(self):
        *_,a=self.go({'one':[RIGHT],'two':[SAME]},None)
        self.assertIn('agree',a.note);self.assertIn('not verified',a.note)
        *_,a=self.go({'one':[RIGHT],'two':[RIGHT]},None)
        self.assertIn('agree',a.note)
    def test_skipping_leaves_it_unverified(self):
        *_,a=self.go({'one':[RIGHT],'two':[WRONG]},lambda q,read:None)
        self.assertIn('unverified',a.note)

    OLD={'m.py':'def clamp(x,low,high):\n    return x\n','test_own.py':T}
    STRONG=T+"    def test_b(self):self.assertEqual([clamp(x,0,3) for x in (-2,-1,0,1,3,4)],[0,0,0,1,3,3])\n"
    only=staticmethod(lambda tree:{'m.py':tree['m.py']})
    def test_weak_project_tests_get_a_second_opinion(self):
        winner,changes,a=self.go({'one':[self.only(LOOSE)],'two':[self.only(RIGHT)],'three':[self.only(WRONG)]},self.owner,self.OLD)
        self.assertEqual((winner,changes['m.py']),('two',RIGHT['m.py']))
        self.assertIn('Your tests missed',a.note);self.assertNotIn('unverified',a.note)
        self.assertEqual(c.past()['one'][:2],[1,0]);self.assertEqual(c.past()['two'][:2],[1,1]);self.assertNotIn('three',c.past())
    def test_bugs_that_change_nothing_do_not_count(self):
        with mock.patch.dict(e.cfg,test_command='python -m unittest discover -v'):
            for own,want in ((self.STRONG,0),(T.replace('clamp(5,0,3),3','clamp(1,0,3),1'),2)):
                files={**self.OLD,'test_own.py':own};lost,tried=c.Checks(files,self.only(LONG),'fix clamp',lambda *x:None).missed()
                self.assertEqual(lost,want);self.assertGreaterEqual(tried,2)
            self.assertIsNone(c.Checks({'m.py':'X=1\n'},{'m.py':'X=2\n'},'x',lambda *x:None).missed())
    def test_strong_tests_spare_the_second_model(self):
        winner,changes,a=self.go({'one':[self.only(LONG)],'two':[self.only(SAME)]},self.owner,{**self.OLD,'test_own.py':self.STRONG})
        self.assertEqual((winner,self.asked,a.note),('one',[],''));self.assertNotIn('two',c.past())
    def test_agreement_asks_nothing(self):
        winner,_,a=self.go({'one':[self.only(RIGHT)],'two':[self.only(SAME)]},self.owner,self.OLD)
        self.assertEqual((winner,self.asked),('one',[]));self.assertIn('agree',a.note)
    def test_lone_edit_gets_one_question_and_never_means_never(self):
        winner,*_=self.go({'one':[self.only(RIGHT)]},self.owner,self.OLD)
        self.assertEqual((winner,len(self.asked)),('one',1))
        winner,*_=self.go({'one':[self.only(WRONG)],'two':[self.only(RIGHT)]},self.owner,self.OLD,council_second_opinion='never')
        self.assertEqual((winner,self.asked),('one',[]))
        winner,*_=self.go({'one':[self.only(WRONG)],'two':[self.only(RIGHT)]},None,self.OLD)
        self.assertEqual(winner,'one')

    def test_suggested_tests_need_a_tick_and_catch_the_bugs(self):
        self.addCleanup(c.offered.clear)
        files={**self.OLD,'test_own.py':T.replace('clamp(5,0,3),3','clamp(1,0,3),1'),'test_approved_results.py':''};ch=self.only(LONG)
        with mock.patch.dict(e.cfg,test_command='python -m unittest discover -v'):
            a=c.Attempts(self.dir,files,lambda *x:None)
            made=lambda f:c.Checks(f,ch,'fix clamp',lambda *x:None)
            before=made(files);tips=c.suggest('p',files,ch,before,a.run)
            self.assertTrue(1<=len(tips)<=3 and all(x.startswith('clamp(') for x in tips),tips)
            self.assertEqual(c.approved('p',files,ch,[]),{})
            for bad in (('q',ch,[0]),('p',{'m.py':'x=1'},[0]),('p',ch,[9]),('p',ch,[True]),('p',ch,'0')):
                with self.assertRaises(ValueError):c.approved(bad[0],files,*bad[1:])
            new=c.approved('p',files,ch,list(range(len(tips))));self.assertEqual(list(new),['test_approved_results_2.py'])
            a=c.Attempts(self.dir,{**files,**new},lambda *x:None)
            self.assertTrue(a.run(ch)[0])
            after=made({**files,**new})
            self.assertTrue(before.live());self.assertEqual(after.live(),[])
            self.assertEqual(c.suggest('p',{**files,**new},ch,after,a.run),[])
            self.assertEqual(c.offered,{})

    def test_checks_share_sandbox_runs(self):
        calls=[]
        def box(files,cmd,*a):calls.append(cmd);return localbox(files,cmd)
        files={**self.OLD,'test_own.py':T.replace('clamp(5,0,3),3','clamp(1,0,3),1')};ch=self.only(LONG)
        with mock.patch.object(st,'sandbox',box),mock.patch.dict(e.cfg,test_command='python -m unittest discover -v'):
            a=c.Attempts(self.dir,files,lambda *x:None);a.goal='tidy clamp'
            self.assertTrue(a.test(json.dumps(ch))[0])
            k=a.checks(ch);k.missed();k.unproven();c.suggest('p',files,ch,k,a.run);w.effects(files,ch,'x',k.seen)
            self.assertEqual(len(calls),4,calls) # Tests, comparison, planted bugs, suggested tests.
            a.locked={'test_z.py':w.test_file([(('m','clamp','(-1, 0, 3)'),'0')])}
            self.assertIsNot(a.checks({**ch,**a.locked}),k);self.assertIs(a.checks(ch).seen,k.seen)
            self.assertLess(a.checks(ch).missed()[0],k.missed()[0]);self.assertEqual(len(calls),5)
    def test_many_variants_judged_like_single_runs(self):
        files={'m.py':'def f():\n    return 1\n','test_m.py':'import unittest,m\nclass T(unittest.TestCase):\n    def test_a(self):self.assertEqual(m.f(),1)\n'}
        variants=[{},{'m.py':'def f():\n    return 2\n'},{'m.py':'def f(:\n'},{'test_m.py':''},{'m.py':'import os\nos._exit(0)\n'},{'pkg/n.py':'x=1\n'}]
        for cmd in ('python -m unittest discover -v','python -m unittest discover -v "-p" test*.py'):
            with mock.patch.dict(e.cfg,test_command=cmd.replace('"','') if '"' in cmd else cmd):
                self.assertEqual(c.many(files,variants),[True,False,False,False,False,True])
        with mock.patch.dict(e.cfg,test_command='python -m unittest discover -v'):
            self.assertEqual(c.many(files,[{'m.py':'while True:pass\n'},{}],seconds=2),[])
        with mock.patch.object(st,'sandbox',lambda *a:(0,'nonsense')):self.assertEqual(c.many(files,[{}]),[])

class Crash(Boxed):
    OLD='def first(v,n):\n    return v[:n]\n'
    def check(self,new,goal='speed up first'):
        return w.crashes({'m.py':self.OLD,'test_m.py':'first([1,2,3],2)\n'},{'m.py':new},goal)
    def test_new_crash_is_named(self):
        self.assertIn('raises IndexError',self.check('def first(v,n):\n    return [v[i] for i in range(n)]\n'))
        self.assertEqual(self.check('def first(v,n):\n    return list(v)[:n]\n'),'')
    def test_changed_results_are_listed(self):
        files={'m.py':self.OLD,'test_m.py':'first([1,2,3],2)\n'}
        got=w.effects(files,{'m.py':'def first(v,n):\n    return v[:max(n,0)]\n'},'fix first')
        self.assertTrue(1<=len(got)<=3);self.assertTrue(all('-' in x.split(') ')[0] and 'before: returns' in x for x in got[:-1]),got);self.assertIn('same as before',got[-1])
        self.assertEqual(w.effects(files,{'m.py':'def first(v,n):\n    return list(v)[:n] if type(v) is list else v[:n]\n'},'tidy'),[])
        self.assertEqual(w.effects({},{'m.py':self.OLD},'x'),[])
    def test_deliberate_errors_are_exempt(self):
        new='def first(v,n):\n    if n<0:raise ValueError(n)\n    return v[:n]\n'
        self.assertEqual(self.check(new),'')
        self.assertEqual(self.check('def first(v,n):\n    return [v[i] for i in range(n)]\n','Reject large n'),'')
    def attempts(self):
        test='import unittest,m\nclass T(unittest.TestCase):\n    def test_a(self):self.assertEqual(m.first([1,2,3],2),[1,2])\n'
        a=c.Attempts(self.dir,{'m.py':self.OLD,'test_m.py':test},lambda *x:None);a.compact=False
        return a
    def test_first_crash_retries_and_a_second_opinion_is_accepted(self):
        bad='def first(v,n):\n    return [v[i] for i in range(n)]\n'
        with mock.patch.dict(e.cfg,test_command='python -m unittest discover -v'):
            a=self.attempts()
            passed,why,_=a.test(json.dumps({'m.py':bad}));self.assertFalse(passed);self.assertIn('worked before',why)
            self.assertFalse(a.test(json.dumps({'m.py':bad}))[0])
            passed,_,ch=a.test(json.dumps({'m.py':bad.replace('[v[i] for i in','[v[j] for j in')}))
            self.assertTrue(passed);self.assertIn('Warning',a.note)
    def test_uncovered_change_is_reported_not_removed(self):
        files={'m.py':'def a():\n    return 1\n\ndef b():\n    return 1\n','test_m.py':'import unittest,m\nclass T(unittest.TestCase):\n    def test_a(self):self.assertEqual(m.a(),2)\n'}
        with mock.patch.dict(e.cfg,test_command='python -m unittest discover -v'):
            a=c.Attempts(self.dir,files,lambda *x:None);ch={'m.py':files['m.py'].replace('return 1','return 2')}
            self.assertEqual(c.Checks(files,ch,'x',lambda *x:None).unproven(),['m.py line 5'])

BASE='import os\n\ndef a(x):\n    return x\n\n\nclass C:\n    def m(self):\n        return 0\n\n    def n(self):\n        return 0\n'
CHECK='import unittest,p\nclass T(unittest.TestCase):\n    def test_a(self):\n        "Doc line."\n        self.assertEqual(p.a(1),2)\n    def test_m(self):self.assertEqual(p.C().m(),1)\n    def test_n(self):self.assertEqual(p.C().n(),4)\n'
class Combine(Boxed):
    def test_partial_fixes_join(self):
        files={'p.py':BASE,'test_p.py':CHECK}
        one={'p.py':BASE.replace('return x','return x+1')}
        two={'p.py':BASE.replace('import os','import os\nimport math').replace('    def m(self):\n        return 0','    def m(self):\n        return helper()')+'\n\ndef helper():\n    return math.floor(1.5)\n'}
        three={'p.py':BASE.replace('    def n(self):\n        return 0','    def n(self):\n        return 4')}
        runs=[]
        def run(ch):
            code,out=localbox({**files,**ch},'python -m unittest discover -v');runs.append(1)
            r=combine.results(out);self.assertEqual(len(r),3,out)
            return code==0,{k for k,v in r.items() if not v}
        out=combine.pool(files,[(x,run(x)[1]) for x in (one,two,three)],run)
        self.assertTrue(run(out)[0]);self.assertLessEqual(len(runs),6)
        self.assertIsNone(combine.pool(files,[(one,run(one)[1])],run))
    def test_conflicting_edits_are_left_alone(self):
        self.assertIsNone(combine.merge({'p.py':BASE},{'p.py':BASE.replace('return x','return 1')},{'p.py':BASE.replace('return x','return 2')}))

class Questions(Case):
    def test_answers_reach_the_waiting_job(self):
        import forge
        sent=[];q=dict(call='f(1)',options=['returns 1','returns 2'],before='')
        def reply():
            while not any(k=='ask' for k,_ in sent):time.sleep(.01)
            number=next(v['id'] for k,v in sent if k=='ask')
            for bad in (dict(id='x',kind='skip'),dict(id=number,kind='pick',value=5),dict(id=number,kind='typed',value='nope')):
                try:forge.answer_owner(bad);sent.append(('bad',bad))
                except ValueError:pass
            forge.answer_owner(dict(id=number,kind='pick',value=1))
        t=threading.Thread(target=reply);t.start()
        got=forge.ask_owner(lambda *a:sent.append(a),wait=5)(q,w.typed);t.join()
        self.assertEqual(got,('pick',1));self.assertFalse([x for x in sent if x[0]=='bad']);self.assertEqual(sent[-1][0],'asked')
        self.assertIsNone(forge.ask_owner(lambda *a:None,wait=0)(q,w.typed))
        with self.assertRaises(ValueError):forge.answer_owner(dict(id='x',kind='skip'))
