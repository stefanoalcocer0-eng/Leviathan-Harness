import http.client,json,re,threading
from tests.support import *
import bundle,deep,forge,safeio,studio

class Bundle(Case):
    def setUp(self):
        super().setUp()
        self.data=b'fake weights'*50
        self.path=self.model('helper-coder',self.data)
        self.path.write_bytes(self.data)
        self.out=self.dir/'bundle'
    def test_round_trip(self):
        bundle.create(self.out,['coder'])
        self.assertIn('Alibaba',(self.out/'NOTICE.txt').read_text())
        self.assertTrue((self.out/'licenses/coder-LICENSE.txt').is_file())
        self.path.unlink()
        bundle.install(self.out)
        self.assertEqual(self.path.read_bytes(),self.data)
        e.trusted('helper-coder')
    def test_refuses_unverified_license_and_revision(self):
        for role in ('cudart','unknown'):
            with self.assertRaises(ValueError):bundle.create(self.out,[role])
        with mock.patch.dict(e.catalog,{'helper-coder':dict(e.catalog['helper-coder'],revision='other')}):
            with self.assertRaisesRegex(ValueError,'different revision'):bundle.create(self.out,['coder'])
        self.assertFalse(self.out.exists())
    def test_tampered_or_incomplete(self):
        bundle.create(self.out,['coder'])
        self.path.unlink()
        (self.out/'models/tiny.gguf').write_bytes(b'x'*len(self.data))
        with self.assertRaisesRegex(ValueError,'Checksum'):bundle.install(self.out)
        self.assertFalse(self.path.exists())
        (self.out/'bundle.json').unlink()
        with self.assertRaisesRegex(ValueError,'Incomplete'):bundle.install(self.out)
    def test_every_real_record_matches_its_pin(self):
        for role in ('scout','coder','review','qwen4','deepseek'):
            if role!='coder':bundle.licensed(role)

class Console(Case):
    def setUp(self):
        super().setUp()
        self.server=forge.ThreadingHTTPServer(('127.0.0.1',0),forge.Console)
        port=self.server.server_port
        for p in (mock.patch.object(forge,'launch','L'*43),mock.patch.object(forge.Console,'allowed',lambda s:True)):
            p.start();self.addCleanup(p.stop)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.port=port
    def call(self,method,path,headers={},body=None):
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=10)
        c.request(method,path,body,headers)
        r=c.getresponse()
        return r.status,dict(r.getheaders()),r.read().decode()
    def test_link_is_single_use_and_page_token_works(self):
        self.assertEqual(self.call('GET','/')[0],403)
        self.assertEqual(self.call('GET','/?key=wrong')[0],403)
        status,h,_=self.call('GET','/?key='+'L'*43)
        self.assertEqual(status,303)
        self.assertEqual(self.call('GET','/?key='+'L'*43)[0],403)
        cookie=h['Set-Cookie'].split(';')[0]
        self.assertIn('HttpOnly',h['Set-Cookie'])
        status,_,page=self.call('GET','/',{'Cookie':cookie})
        self.assertEqual(status,200)
        # v8 regression: the page sent a header name the server did not accept.
        name,value=re.search(r"headers:\{'([^']+)':'([^']+)'",page).groups()
        status,_,body=self.call('POST','/action',{name:value},b'{"op":"status"}')
        self.assertEqual((status,json.loads(body.splitlines()[0])[0]),(200,'status'))
        self.assertEqual(self.call('POST','/action',{},b'{"op":"status"}')[0],403)
        # The page carries its own scene and loads nothing from the internet.
        self.assertNotIn('/*OCEAN*/',page)
        self.assertNotRegex(page,r'(?:src|href)="https?:|@import|url\(["\']?https?:')
        self.assertIn("default-src 'self'",self.call('GET','/',{'Cookie':cookie})[1]['Content-Security-Policy'])

class Agent(Case):
    def test_pass_needs_real_tests(self):
        self.assertTrue(studio.genuine(0,'...\nRan 3 tests in 0.1s\n\nOK'))
        for code,out in ((0,'OK'),(0,'Ran 0 tests in 0s\nOK'),(1,'Ran 3 tests in 1s'),(0,'Ran 2 tests in 0s\nOK (skipped=1)')):
            self.assertFalse(studio.genuine(code,out))
        for name in ('unittest.py','json/__init__.py'):
            with self.assertRaises(ValueError):studio.guard_new(name,{})
        studio.guard_new('test_solution.py',{})
        studio.guard_new('types.py',{'types.py':''}) # Already in the project.
    def test_damaged_history_does_not_block_chat(self):
        (e.STATE/'chat-demo.json').write_text('[{"role":')
        self.assertEqual(studio.history('demo'),[])
    def test_crlf_preserved(self):
        root=self.dir/'p';root.mkdir()
        (root/'a.py').write_bytes(b'x=1\r\n')
        studio.save(root,{'a.py':'x=2\ny=3\n'})
        self.assertEqual((root/'a.py').read_bytes(),b'x=2\r\ny=3\r\n')
    def test_draft_flags_can_draft(self):
        s=dict(overrides=[],direct=True,ram_cache=0,cache=0,micro=8,trace=False)
        args=[]
        with mock.patch.dict(e.cfg['deepseek'],draft_tokens=2):deep.configure(s,args,{})
        self.assertIn('ngram-map-k',args)
        self.assertNotIn('ngram-simple',args)
        with mock.patch.object(e,'active',dict(draft_tokens=2)):
            self.assertTrue(deep.draft_warning(dict(predicted_n=64)))
            self.assertIsNone(deep.draft_warning(dict(predicted_n=64,draft_n=8)))

class Launch(Case):
    def test_inherited_server_options_removed(self):
        p=self.model('helper-coder',b'm'*10);p.write_bytes(b'm'*10)
        seen={}
        def popen(args,env,**k):
            seen.update(env)
            raise RuntimeError('captured')
        s=dict(name='helper-coder',layers=0,ctx=512,threads=1,batch=8,micro=8,kv='f16',flash='on',cache=0,temp=0)
        exe=self.dir/'bin/llama-server';exe.parent.mkdir();exe.touch()
        with mock.patch.dict(os.environ,{'LLAMA_ARG_TOOLS':'all','LEVIATHAN_AGENT_KEY':'k'}),mock.patch.object(e,'runtime',lambda c:exe),\
             mock.patch('subprocess.Popen',popen),mock.patch.object(e,'hardware',lambda:dict(ram=64,free=64,available=0)):
            with self.assertRaisesRegex(RuntimeError,'captured'):e.start(s)
        self.assertFalse({k for k in seen if k.startswith('LLAMA_ARG_') or k=='LEVIATHAN_AGENT_KEY'})
if __name__=='__main__':unittest.main()
