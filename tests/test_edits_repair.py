"""Format slips are repaired only when the result is certain."""
import json
from tests.support import *
import edits,studio as st

SRC='def f(x):\n    if x:\n        return 1\n    return 2\n\ndef g(x):\n    return 3\n'
class Repair(unittest.TestCase):
    def ask(self,raw,src=SRC):return edits.parse(raw,{'m.py':src},True)['m.py']
    def test_text_around_and_raw_newlines(self):
        good=json.dumps({'m.py':[{'old':'    return 2\n','new':'    y=5\n    return y\n'}]})
        want=SRC.replace('    return 2\n','    y=5\n    return y\n')
        self.assertEqual(self.ask('Here it is:\n```json\n'+good+'\n```\nDone.'),want)
        self.assertEqual(self.ask(good.replace('\\n','\n')),want)
    def test_lost_indent_and_trailing_spaces(self):
        op=lambda old,new:json.dumps({'m.py':[{'old':old,'new':new}]})
        self.assertEqual(self.ask(op('if x:\n    return 1','if x:\n    y=0\n    return 1')),SRC.replace('        return 1','        y=0\n        return 1'))
        self.assertEqual(self.ask(op('    return 3  ','    return 4')),SRC.replace('return 3','return 4'))
    def test_unclear_edits_still_fail_with_the_first_reason(self):
        twice=SRC+'\ndef h(x):\n    return 3\n'
        for raw,src in ((json.dumps({'m.py':[{'old':'return 3 ','new':'return 4'}]}),twice),(json.dumps({'m.py':[{'old':'gone','new':'x'}]}),SRC),
                        ('{"m.py":[{"old":"return 3"}]}',SRC),('no json',SRC),(json.dumps({'m.py':[{'old':'return 3  ','new':'return ('}]}),SRC)):
            with self.assertRaises(ValueError):self.ask(raw,src)
        with self.assertRaisesRegex(ValueError,'did not match'):self.ask(json.dumps({'m.py':[{'old':'gone','new':'x'}]}))

class Quotes(unittest.TestCase):
    SRC='def f(x):\n    print("a", x)\n    return {"k": "v"}\n'
    def test_unescaped_quotes(self):
        raw='{"m.py":[{"old":"    print("a", x)","new":"    print("", x, "b")"},{"old":"{"k": "v"}","new":"{"k": "w"}"}],"test_n.py":"import m\\nassert m.f("q")["k"] == "w"\\n"}'
        got=edits.parse(raw,{'m.py':self.SRC},True)
        self.assertEqual(got['m.py'],'def f(x):\n    print("", x, "b")\n    return {"k": "w"}\n')
        self.assertEqual(got['test_n.py'],'import m\nassert m.f("q")["k"] == "w"\n')
    def test_unclear_text_is_refused(self):
        for raw in ('{"m.py":[{"old":"    print("a", x)","new":"    print("b"}]}','{"m.py":[{"old":"    print("a", x)","new":"x=1',
                    '{"m.py":[{"old":"    print("a", x)","new":"    print(1)"}],"m.py":"x"}','{"n.py":"x = ("a""}'):
            with self.assertRaises(ValueError):edits.parse(raw,{'m.py':self.SRC},True)

class Named(unittest.TestCase):
    def test_named_function_is_shown_whole(self):
        noise=''.join(f'def parse_{i}(value,limit):\n    "Parse value up to the limit."\n    return value[:limit]+{i}\n\n' for i in range(60))
        files={'other.py':noise,'core.py':noise.replace('parse_','read_')+'def flush(q):\n    for x in q:\n        x.close()\n    return len(q)\n'}
        out=st.retrieve(files,'Fix flush in core.py so parse value limit is kept',900)
        self.assertIn('return len(q)',out);self.assertLess(out.index('def flush'),40)
    def test_class_name_picks_between_equal_methods(self):
        one=lambda c,n:f'class {c}:\n    def close(self):\n        self.flag={n}\n'+''.join(f'        self.a{i}={i}\n' for i in range(12))+'\n'
        files={'io_.py':''.join(one(c,i) for i,c in enumerate(('Reader','Writer','Pipe','Socket')))}
        out=st.retrieve(files,'Fix Pipe.close in io_.py',500)
        self.assertIn('self.flag=2',out);self.assertIn('in class Pipe',out)
        self.assertLess(out.index('self.flag=2'),120)
    def test_inner_function_stays_with_its_owner(self):
        src='def outer(x):\n    def inner(y):\n        return y\n    return inner(x)\n'
        self.assertEqual(len(st.pieces('a.py',src)[1]),1)
