"""AI apps found on the computer. Every app and server here is a small stand-in; nothing is contacted."""
import http.server,json,sys,tempfile,threading,time,unittest
from pathlib import Path
from unittest import mock
from tests import support
import council,engine as e,forge,providers as p

GOOD='''
import json,sys
text=sys.stdin.read()
say=lambda **k:print(json.dumps(k),flush=True)
say(type="system",subtype="init");print("not json")
for word in ("Hello ","there"):say(type="stream_event",event=dict(type="content_block_delta",delta=dict(type="text_delta",text=word)))
say(type="stream_event",event=dict(type="content_block_delta",delta=dict(type="thinking_delta",thinking="hidden")))
say(type="result",subtype="success",is_error=False,result="Hello there",usage=dict(input_tokens=len(text),cache_read_input_tokens=5,output_tokens=2))
'''
CODEX='''
import json
say=lambda **k:print(json.dumps(k),flush=True)
say(type="item.completed",item=dict(type="reasoning",text="hidden"))
say(type="item.completed",item=dict(type="agent_message",text="Done"))
say(type="turn.completed",usage=dict(input_tokens=3,output_tokens=1))
'''
BAD='import json;print(json.dumps(dict(type="result",subtype="success",is_error=True,result="Not logged in")))'
CUT='import json;print(json.dumps(dict(type="stream_event",event=dict(delta=dict(type="text_delta",text="half")))))'
SLOW='import subprocess,sys,time;subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"]);time.sleep(60)'

class Providers(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.state=Path(d.name)
        self.sent=[]
        for x in (mock.patch.object(e,'STATE',self.state),mock.patch.object(e,'active',{}),mock.patch.object(e,'proc',None),
                  mock.patch.object(p,'account',lambda n:'ready'),mock.patch.object(e,'message',lambda s:None)):
            x.start();self.addCleanup(x.stop)
        e.cancel.clear();self.addCleanup(e.cancel.clear)
    def emit(self,*a):self.sent.append(a)
    def ask(self,script,name='claude',text='hi'):
        p.allow(name);p.use(f'provider:{name}:','Balanced')
        with mock.patch.object(p,'command',lambda n,m:[sys.executable,'-c',script]):
            return e.generate([dict(role='user',content=text)],self.emit)
    def test_replies_stream_and_count_tokens(self):
        text,m=self.ask(GOOD)
        self.assertEqual(text,'Hello there')
        self.assertEqual([v for t,v in self.sent if t=='text'],['Hello ','there'])
        self.assertEqual((m['completion_tokens'],m['total_tokens']),(2,9))
        self.assertEqual(self.ask(CODEX,'codex')[0],'Done')
    def test_failures_are_never_taken_as_answers(self):
        for script,words in ((BAD,'Not logged in'),(CUT,'without finishing'),('import sys;sys.exit("boom")','boom')):
            with self.assertRaisesRegex(RuntimeError,words):self.ask(script)
    def test_stop_ends_the_program_quickly(self):
        threading.Timer(.6,p.interrupt).start()
        begin=time.monotonic()
        with self.assertRaises(InterruptedError):self.ask(SLOW)
        self.assertLess(time.monotonic()-begin,12)
        self.assertIsNone(p.running)
    def test_nothing_is_sent_without_consent_or_with_a_secret(self):
        with self.assertRaises(p.Unavailable):p.use('provider:claude:','Balanced')
        with self.assertRaisesRegex(ValueError,'not sent'):self.ask(GOOD,text='password = "hunter2hunter2"')
        p.disconnect('claude')
        with self.assertRaises(p.Unavailable):p.use('provider:claude:','Balanced')
    def test_programs_run_without_tools_and_without_the_prompt_in_the_command(self):
        with mock.patch.object(p.shutil,'which',lambda n:'/bin/'+n):
            claude,codex=p.command('claude','opus'),p.command('codex','')
        self.assertEqual(claude[claude.index('--tools')+1],'')
        self.assertIn('--strict-mcp-config',claude)
        self.assertEqual(codex[codex.index('--sandbox')+1],'read-only')
        for bad in ('--dangerously-skip-permissions','--dangerously-bypass-approvals-and-sandbox'):self.assertNotIn(bad,claude+codex)
    def test_unknown_choices_are_refused(self):
        for bad in ('provider:evil:x','provider:claude:--flag','claude'):
            with self.assertRaises(ValueError):p.split(bad)
    def test_council_asks_connected_accounts_last(self):
        p.council(['claude'])
        self.assertEqual(p.council(),[]) # Not connected yet.
        p.allow('claude')
        order=[]
        with mock.patch.object(council,'roster',lambda h:['small']),mock.patch.object(council,'start',lambda n:order.append(n) or (_ for _ in ()).throw(FileNotFoundError('stand-in'))):
            council.solve(self.state,{},'goal',self.emit)
        self.assertEqual(order[:2],['small','provider:claude:'])
        self.assertIn(('log','Council · small, then Claude'),self.sent)
    def test_console_reopens_with_the_last_connected_ai(self):
        self.assertEqual(forge.choice(),forge.selected)
        p.allow('claude');p.remember('provider:claude:opus')
        self.assertEqual(forge.choice(),'provider:claude:opus')
        p.disconnect('claude')
        self.assertEqual(forge.choice(),forge.selected)
    def test_signin_answer_comes_from_the_app(self):
        for body,want in (('{"loggedIn": true}','ready'),('{"loggedIn": false}','signin')):
            run=mock.Mock(return_value=mock.Mock(stdout=body.encode(),returncode=0))
            with mock.patch.object(p.shutil,'which',lambda n:'x'),mock.patch.object(p.subprocess,'run',run):self.assertEqual(ACCOUNT('claude'),want)
        with mock.patch.object(p.shutil,'which',lambda n:None):self.assertEqual(ACCOUNT('claude'),'missing')

ACCOUNT=p.account

class Local(unittest.TestCase):
    def setUp(self):
        class Ollama(http.server.BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def out(self,data):self.send_response(200);self.end_headers();self.wfile.write(data)
            def do_GET(self):self.out(json.dumps(dict(models=[dict(name='small:1b'),dict(name='big:cloud'),dict(name='far',remote_host='https://x')])).encode())
            def do_POST(self):
                Ollama.body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                self.out(b''.join(json.dumps(x).encode()+b'\n' for x in Ollama.rows))
        self.handler=Ollama
        Ollama.rows=[dict(message=dict(content='Hi')),dict(done=True,prompt_eval_count=4,eval_count=1)]
        s=http.server.ThreadingHTTPServer(('127.0.0.1',0),Ollama)
        threading.Thread(target=s.serve_forever,daemon=True).start();self.addCleanup(s.server_close);self.addCleanup(s.shutdown)
        for x in (mock.patch.dict(p.SERVERS['ollama'],port=s.server_port),mock.patch.object(e,'active',{}),mock.patch.object(e,'proc',None),mock.patch.object(e,'message',lambda s:None)):
            x.start();self.addCleanup(x.stop)
        e.cancel.clear()
    def test_only_models_that_run_here_are_listed(self):
        self.assertEqual(p.server('ollama'),['small:1b'])
        with self.assertRaises(p.Unavailable):p.use('provider:ollama:big:cloud','Balanced')
    def test_reply_and_a_cut_reply(self):
        p.use('provider:ollama:small:1b','Balanced')
        text,m=p.generate([dict(role='user',content='x')],lambda *a:None)
        self.assertEqual((text,m['total_tokens'],self.handler.body['model']),('Hi',5,'small:1b'))
        self.handler.rows=self.handler.rows[:1]
        with self.assertRaisesRegex(RuntimeError,'Incomplete'):p.generate([dict(role='user',content='x')],lambda *a:None)
