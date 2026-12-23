"""The opt-in solved-task store."""
import json
from tests.support import *
import edits,learn as l

OLD='a=1\nb=2\n\ndef f():\n    return a\n\n'+'c=3\n'
class Learn(Case):
    def setUp(self):
        super().setUp()
        l.pending.clear();self.addCleanup(l.pending.clear)
        p=mock.patch.dict(e.cfg,learn=True);p.start();self.addCleanup(p.stop)
    def keep(self,goal='fix parser header length',project='p',new=None,evidence='project tests',example=''):
        ch={'m.py':new or OLD.replace('return a','return a+1')}
        l.offer(project,goal,{'m.py':OLD},ch,'one',evidence,example)
        return l.applied(ch)
    def test_off_by_default(self):
        self.assertIs(json.loads((ROOT/'config.json').read_text())['learn'],False)
        with mock.patch.dict(e.cfg,learn=False):self.assertFalse(self.keep())
        self.assertEqual(l.rows(),[])
    def test_only_applied_and_proven_work_is_kept(self):
        self.assertFalse(self.keep(evidence=''))
        l.offer('p','g',{'m.py':OLD},{'m.py':'x=1\n'},'one','project tests')
        self.assertFalse(l.applied({'m.py':'x=2\n'}));self.assertFalse(l.applied({'m.py':'x=1\n'}))
        self.assertTrue(self.keep());self.assertTrue(self.keep());self.assertEqual(len(l.rows()),1)
    def test_secrets_are_not_kept(self):
        self.assertFalse(self.keep(new=OLD+'api_key="abcdefgh12345"\n'))
        self.assertFalse(l.file().exists())
    def test_example_needs_a_clear_match(self):
        self.keep();self.keep('rename the billing invoice exporter','q',OLD+'d=4\n')
        text,_=l.example('parser drops the header length')
        self.assertTrue(text=='' or 'parser header' in text)
        self.assertEqual(l.example('unrelated words entirely')[0],'')
        shown=[l.example(f'parser header length case {i}')[0] for i in range(60)]
        self.assertTrue(30<sum(map(bool,shown))<60)
    def test_second_generation_is_never_an_example(self):
        self.keep(example='x')
        self.assertEqual(l.example('fix parser header length again'),('',False))
    def test_switches_itself_off_when_it_does_not_help(self):
        for i in range(45):l.used('x',i%3==0)
        for i in range(8):l.used('',True)
        self.assertFalse(l.helps());self.assertEqual(l.example('fix parser header length'),('',False))
    def test_damaged_lines_are_skipped(self):
        self.keep()
        with l.file().open('a') as f:f.write('{"goal":')
        self.assertEqual(len(l.rows()),1)
    def test_export_edits_rebuild_the_result(self):
        for i in range(12):self.keep(f'task {i}',f'proj{i%6}')
        n=l.export(self.dir/'state/out')
        self.assertEqual(sum(n.values()),12)
        groups={}
        for side in ('train','heldout'):
            for line in (self.dir/f'state/out-{side}.jsonl').read_text().splitlines():
                r=json.loads(line);groups.setdefault(r['meta']['group'],set()).add(side)
                got=edits.parse(r['messages'][2]['content'],{'m.py':OLD},True)
                self.assertEqual(got['m.py'],OLD.replace('return a','return a+1'))
        self.assertTrue(all(len(v)==1 for v in groups.values()))
    def test_forget(self):
        self.keep();l.forget();self.assertEqual(l.rows(),[])
