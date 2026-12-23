"""Which source lines reach the model."""
from tests.support import *
import studio as st

class Retrieve(unittest.TestCase):
    def setUp(self):
        self.files={f'pkg/m{i}.py':''.join(f'def helper_{i}_{j}(x):\n    y = x + {j}\n    return y\n\n' for j in range(12)) for i in range(40)}
        self.files['pkg/net.py']='import os\n\ndef unrelated():\n    pass\n\n@cached\ndef parseHeader(raw):\n    size = raw[0]\n    return size\n'
    def test_finds_the_function_in_a_small_budget(self):
        for goal in ('Fix parseHeader','the parse header step is wrong'):
            for budget in (300,900,4096):
                out=st.retrieve(self.files,goal,budget)
                self.assertIn('@cached\ndef parseHeader(raw):\n    size = raw[0]',out)
                self.assertLessEqual(len(out),budget)
    def test_small_project_is_sent_whole(self):
        files={'a.py':'x=1\n','b.py':'y=2\n'}
        self.assertEqual(st.retrieve(files,'anything',500),'\nFILE a.py\nx=1\n\nFILE b.py\ny=2\n')
    def test_no_match_still_returns_files(self):
        out=st.retrieve(self.files,'zzz qqq',600)
        self.assertIn('FILE ',out);self.assertLessEqual(len(out),600)
    def test_broken_python_and_other_languages(self):
        files={'a.py':'def broken(:\n'*50,'b.go':'package x\n'*60+'func ParseThing(a int) int {\n  return a\n}\n'}
        self.assertIn('func ParseThing',st.retrieve(files,'fix parse thing',200))
