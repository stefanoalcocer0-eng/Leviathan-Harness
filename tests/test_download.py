import json,os,signal,subprocess,sys,time,unittest
from tests.support import *

CHILD='''
import sys,os
sys.path.insert(0,sys.argv[1])
import engine as e
from pathlib import Path
d=Path(sys.argv[2]);e.STATE=d/'state';e.RECEIPTS=d/'state/verified.json'
e.fetch(sys.argv[3],d/'models/m.gguf',int(sys.argv[4]),sys.argv[5])
'''
class Download(Case):
    data=os.urandom(3_000_000)
    def child(self,url,data):
        return subprocess.Popen([sys.executable,'-c',CHILD,str(ROOT),str(self.dir),url,str(len(data)),sha(data)],
                                stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    def server(self,data=None,**k):
        s,url=serve(data or self.data,**k)
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return s,url
    @property
    def target(self):return self.dir/'models/m.gguf'

    def test_clean_download_leaves_receipt(self):
        _,url=self.server()
        e.fetch(url,self.target,len(self.data),sha(self.data))
        self.assertEqual(self.target.read_bytes(),self.data)
        self.assertEqual(json.loads(e.RECEIPTS.read_text())[str(self.target)]['sha256'],sha(self.data))

    def test_kill_then_resume(self):
        data=os.urandom(24*1024*1024)
        _,url=self.server(data,delay=.004)
        p=self.child(url,data)
        part=self.target.with_name('m.gguf.part')
        end=time.monotonic()+30
        while time.monotonic()<end and not (part.exists() and part.stat().st_size>4_000_000):time.sleep(.01)
        p.kill();p.communicate()
        self.assertFalse(self.target.exists())
        self.assertGreater(part.stat().st_size,0)
        e.fetch(url,self.target,len(data),sha(data)) # The dead process's lock is gone.
        self.assertEqual(sha(self.target.read_bytes()),sha(data))

    def test_two_installers_cannot_corrupt(self):
        data=os.urandom(12*1024*1024)
        _,url=self.server(data,delay=.004)
        jobs=[self.child(url,data) for _ in range(2)]
        out=[j.communicate(timeout=60)[0].decode() for j in jobs]
        self.assertEqual(sha(self.target.read_bytes()),sha(data))
        self.assertIn(0,[j.returncode for j in jobs])
        for j,text in zip(jobs,out):
            if j.returncode:self.assertIn('is running',text)

    def test_truncated_body_retries(self):
        _,url=self.server(cut=1_000_000)
        with mock.patch('time.sleep'):e.fetch(url,self.target,len(self.data),sha(self.data))
        self.assertEqual(self.target.read_bytes(),self.data)

    def test_corrupt_bytes_quarantined(self):
        _,url=self.server(b'\0'*len(self.data))
        with self.assertRaisesRegex(ValueError,'Bad checksum'):e.fetch(url,self.target,len(self.data),sha(self.data))
        self.assertFalse(self.target.exists())
        self.assertEqual(len(list(self.target.parent.glob('*.bad-*'))),1)

    def test_ignored_range_keeps_partial(self):
        part=self.target.with_name('m.gguf.part')
        part.write_bytes(self.data[:1000])
        _,url=self.server(ignore_range=True)
        with self.assertRaisesRegex(ValueError,'ignored Range'):e.fetch(url,self.target,len(self.data),sha(self.data))
        self.assertEqual(part.read_bytes(),self.data[:1000])

    def test_oversize_partial_recovers(self):
        self.target.with_name('m.gguf.part').write_bytes(self.data+b'extra')
        _,url=self.server()
        e.fetch(url,self.target,len(self.data),sha(self.data))
        self.assertEqual(self.target.read_bytes(),self.data)

    def test_existing_weights_never_overwritten(self):
        mine=b'x'*len(self.data)
        self.target.write_bytes(mine)
        s,url=self.server()
        with self.assertRaisesRegex(ValueError,'Existing file differs'):e.fetch(url,self.target,len(self.data),sha(self.data))
        self.assertEqual((self.target.read_bytes(),s.hits),(mine,0))

class Verify(Case):
    def test_same_size_change_is_noticed(self):
        p=self.model('helper-coder',b'good'*100)
        p.write_bytes(b'good'*100)
        e.trusted('helper-coder') # No receipt, older install, still allowed.
        self.assertTrue(e.verify('helper-coder'))
        e.trusted('helper-coder')
        p.write_bytes(b'evil'*100)
        os.utime(p,ns=(1,1))
        with self.assertRaisesRegex(ValueError,'changed after verification'):e.trusted('helper-coder')
        self.assertFalse(e.verify('helper-coder'))
        self.assertEqual(p.read_bytes(),b'evil'*100) # Verify only reports.

class Runtime(Case):
    def setUp(self):
        super().setUp()
        import io,tarfile
        buf=io.BytesIO()
        with tarfile.open(fileobj=buf,mode='w:gz') as t:
            info=tarfile.TarInfo('build/llama-server');info.size=5;info.mode=0o755
            t.addfile(info,io.BytesIO(b'hello'))
        self.archive=buf.getvalue()
        s,url=serve(self.archive)
        self.addCleanup(s.server_close);self.addCleanup(s.shutdown)
        self.root=self.dir/'src';self.root.mkdir()
        (self.root/'runtime.json').write_text(json.dumps({'x-ubuntu-x64.tar.gz':[url,len(self.archive),'sha256:'+sha(self.archive)]}))
        p=mock.patch.object(e,'ROOT',self.root);p.start();self.addCleanup(p.stop)
    @unittest.skipIf(os.name=='nt','Linux archive layout')
    def test_install_repair_and_interruption(self):
        binary=e.runtime(False)
        self.assertEqual(binary.read_bytes(),b'hello')
        binary.write_bytes(b'he') # Truncated by a crash or a virus scanner.
        self.assertEqual(e.runtime(False).read_bytes(),b'hello')
        self.assertTrue((e.STATE/'cpu-b13359.previous').exists())
        shutil.rmtree(e.STATE/'cpu-b13359')
        with mock.patch('tarfile.TarFile.extractall',side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):e.runtime(False)
        self.assertFalse((e.STATE/'cpu-b13359').exists())
        self.assertEqual(e.runtime(False).read_bytes(),b'hello')
    @unittest.skipIf(os.name=='nt','Linux archive layout')
    def test_v8_empty_marker_still_accepted(self):
        d=e.STATE/'cpu-b13359/build';d.mkdir(parents=True)
        (d/'llama-server').write_bytes(b'v8')
        (e.STATE/'cpu-b13359/complete').touch()
        self.assertEqual(e.runtime(False).read_bytes(),b'v8')
if __name__=='__main__':unittest.main()
