"""Dispatcher behaviour against mock helper servers on loopback."""
import http.server,json,threading,time
from tests.support import *
import advisors as a

class Helper(http.server.BaseHTTPRequestHandler):
    def log_message(self,*x):pass
    def do_POST(self):
        self.server.calls+=1
        self.rfile.read(int(self.headers['Content-Length']))
        self.server.started.set()
        end=time.monotonic()+self.server.delay
        import select,socket
        while time.monotonic()<end:
            if select.select([self.connection],[],[],.02)[0] and not self.connection.recv(1,socket.MSG_PEEK):
                self.server.dropped.set()
                return
        data=json.dumps(dict(choices=[dict(message=dict(content='advice'))],timings=dict(predicted_n=20,predicted_ms=400))).encode()
        self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers()
        self.wfile.write(data)

class Dispatch(Case):
    def setUp(self):
        super().setUp()
        self.s=http.server.ThreadingHTTPServer(('127.0.0.1',0),Helper)
        self.s.calls=0;self.s.delay=.3;self.s.started=threading.Event();self.s.dropped=threading.Event()
        threading.Thread(target=self.s.serve_forever,daemon=True).start()
        self.addCleanup(self.s.server_close);self.addCleanup(self.s.shutdown)
        a._CACHE.clear();a._HEALTH.clear();self.addCleanup(a._CACHE.clear);self.addCleanup(a._HEALTH.clear);self.addCleanup(e.cancel.clear)
        for p in (mock.patch.dict(a.PORTS,{r:self.s.server_port for r in a.PORTS}),mock.patch.dict(os.environ,{'LEVIATHAN_AGENT_KEY':'k'*40})):
            p.start();self.addCleanup(p.stop)
    def consult(self,q='why',left=5):return a.consult('coder',q,'goal','code',time.monotonic()+left)
    def test_identical_concurrent_requests_run_once(self):
        out=[]
        jobs=[threading.Thread(target=lambda:out.append(self.consult())) for _ in range(4)]
        for j in jobs:j.start()
        for j in jobs:j.join()
        self.assertEqual(([x[0] for x in out],self.s.calls),(['advice']*4,1))
        self.assertEqual(sum(not x[1] for x in out),1)
        self.assertEqual(a._FLIGHT,{})
        self.assertTrue(self.consult()[1])
        self.assertEqual(self.s.calls,1)
    def test_different_question_same_role_is_busy(self):
        t=threading.Thread(target=self.consult);t.start()
        self.s.started.wait(3)
        with self.assertRaisesRegex(RuntimeError,'Busy'):self.consult('other')
        t.join()
    def test_late_answer_is_kept_for_next_time(self):
        with mock.patch.object(a,'request',lambda *x:time.sleep(.1) or dict(choices=[dict(message=dict(content='late'))])):
            with self.assertRaises(TimeoutError):self.consult(left=.05)
        self.assertEqual(self.consult()[:2],('late',True))
    def test_cancel_disconnects_helper(self):
        self.s.delay=20
        threading.Thread(target=lambda:(self.s.started.wait(3),e.cancel.set()),daemon=True).start()
        begin=time.monotonic()
        with self.assertRaises(InterruptedError):a.gather('CALL coder why',['coder'],'goal','code',lambda *x:None)
        self.assertTrue(self.s.dropped.wait(3))
        self.assertLess(time.monotonic()-begin,3)
        end=time.monotonic()+2
        while a._BUSY['coder'].locked() and time.monotonic()<end:time.sleep(.01)
        self.assertFalse(a._BUSY['coder'].locked())
    def test_offline_helper_falls_back_to_plan(self):
        with mock.patch.dict(a.PORTS,coder=1):
            self.assertEqual(a.gather('CALL coder why',['coder'],'g','c',lambda *x:None),'CALL coder why')
    def test_answers_survive_restart_and_question_spacing(self):
        self.s.delay=0
        self.consult('why  is\tit')
        a._CACHE.clear();a._FROM=None
        self.assertEqual(self.consult('why is it')[:2],('advice',True))
        self.assertFalse(self.consult('Why is it')[1])
        self.assertEqual(self.s.calls,2)
    def test_damaged_cache_is_ignored(self):
        self.s.delay=0;a._FROM=None
        (e.STATE/'advisor-cache.json').write_text('[["k",')
        self.assertFalse(self.consult()[1])
    def test_breaker_pauses_probes_and_recovers(self):
        for _ in range(3):a.record('coder')
        with mock.patch.object(a,'request',lambda role,*x:dict(data=[dict(id=role)])):
            seen=['coder' in a.available() for _ in range(5)]
            self.assertEqual(seen,[False]*4+[True])
            a.record('coder')
            self.assertEqual(sum('coder' not in a.available() for _ in range(9)),8)
            a.record('coder',1.)
            self.assertIn('coder',a.available())
    def test_learned_deadline(self):
        self.assertEqual((a.limit('coder'),a.limit('qwen4')),(20,45))
        for _ in range(3):a.record('coder',1.)
        self.assertEqual(a.limit('coder'),8)
        a.record('coder');self.assertEqual(a.limit('coder'),16)
        a.record('coder');self.assertEqual(a.limit('coder'),20)
    def test_total_deadline_stops_a_trickle(self):
        import socket
        srv=socket.create_server(('127.0.0.1',0));self.addCleanup(srv.close)
        def drip():
            conn,_=srv.accept()
            try:
                conn.recv(65536);conn.sendall(b'HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n')
                for _ in range(60):conn.sendall(b' ');time.sleep(.05)
            except OSError:pass
            finally:conn.close()
        threading.Thread(target=drip,daemon=True).start()
        begin=time.monotonic()
        with mock.patch.dict(a.PORTS,coder=srv.getsockname()[1]),self.assertRaises(TimeoutError):self.consult(left=.4)
        self.assertLess(time.monotonic()-begin,1.5)
        self.assertEqual(a.health('coder')['misses'],1)
    def test_hung_role_does_not_starve_the_other(self):
        def fake(role,path,body,timeout):
            if role=='coder':time.sleep(timeout);raise TimeoutError()
            return dict(choices=[dict(message=dict(content='kept'))])
        with mock.patch.object(a,'request',fake),mock.patch.object(a,'limit',lambda r:.4),mock.patch.object(a.schedule_policy,'select',lambda *x:False):
            out=a.gather('CALL coder x\nCALL review y',['coder','review'],'g','c',lambda *x:None)
        self.assertIn('kept',out)
