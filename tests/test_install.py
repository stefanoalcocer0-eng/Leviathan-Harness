"""Clean install, interrupted install, update and rollback, all offline in a temporary copy."""
import base64,hashlib,json,subprocess,sys,zipfile
from tests.support import *
import safeio,update

def fake_wheel(folder):
    """A stand-in psutil so the real pip, hash check and venv run without internet."""
    folder.mkdir(parents=True)
    path=folder/'psutil-7.2.2-py3-none-any.whl'
    info='psutil-7.2.2.dist-info/'
    files={'psutil.py':b'__version__="7.2.2"\n',info+'METADATA':b'Metadata-Version: 2.1\nName: psutil\nVersion: 7.2.2\n',
           info+'WHEEL':b'Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n'}
    record=''.join(f'{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b"=").decode()},{len(d)}\n' for n,d in files.items())
    with zipfile.ZipFile(path,'w') as z:
        for n,d in files.items():z.writestr(n,d)
        z.writestr(info+'RECORD',record+info+'RECORD,,\n')
    return path

class Install(Case):
    def setUp(self):
        super().setUp()
        self.app=self.dir/'app'
        for n in json.loads((ROOT/'source-files.json').read_text()):
            (self.app/n).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/n,self.app/n)
        wheel=fake_wheel(self.app/'vendor/wheels')
        self.lock='psutil==7.2.2 --hash=sha256:'+safeio.digest(wheel)+'\n'
        (self.app/'requirements.lock').write_text(self.lock)
        (self.app/'forge.py').write_text('import sys,psutil;print("STARTED",psutil.__version__,sys.argv[1:])\n')
    def start(self,*args):
        return subprocess.run([sys.executable,'bootstrap.py',*args],cwd=self.app,capture_output=True,text=True,timeout=180)
    def test_clean_repeat_interrupted_and_bad_hash(self):
        r=self.start('info')
        self.assertIn("STARTED 7.2.2 ['info']",r.stdout,r.stderr)
        again=self.start('info')
        self.assertNotIn('Preparing',again.stdout)
        # Killed during ensurepip: python exists, pip does not, no marker.
        (self.app/'.venv/.leviathan-ok').unlink()
        for p in (self.app/'.venv').rglob('site-packages/*'):shutil.rmtree(p) if p.is_dir() else p.unlink()
        fixed=self.start('info')
        self.assertIn('STARTED',fixed.stdout,fixed.stderr)
        # A tampered dependency must not install or mark the environment complete.
        shutil.rmtree(self.app/'.venv')
        (self.app/'requirements.lock').write_text('psutil==7.2.2 --hash=sha256:'+'0'*64+'\n')
        bad=self.start('info')
        self.assertNotEqual(bad.returncode,0)
        self.assertNotIn('STARTED',bad.stdout)
        self.assertFalse((self.app/'.venv/.leviathan-ok').exists())

class Update(Case):
    def setUp(self):
        super().setUp()
        self.app=self.dir/'app'
        self.app.mkdir()
        core={n:(ROOT/n).read_text() for n in ('safeio.py','update.py','bootstrap.py')}
        self.old={**core,'forge.py':'V=1\n','gone.py':'x=1\n','config.json':'{"mine":1}'}
        self.old['source-files.json']=json.dumps(sorted([*self.old,'source-files.json']))
        for n,t in self.old.items():(self.app/n).write_text(t)
        self.new={**core,'forge.py':'V=2\n','added.py':'y=1\n','config.json':'{"theirs":1}'}
        self.new['source-files.json']=json.dumps(sorted([*self.new,'source-files.json']))
        (self.app/'state').mkdir()
        (self.app/'state/weights.gguf').write_bytes(b'weights')
    def pack(self,rows):
        p=self.dir/'new.zip'
        with zipfile.ZipFile(p,'w') as z:
            for n,t in rows.items():z.writestr('Leviathan/'+n,t)
        return p,safeio.digest(p)
    def code(self):return (self.app/'forge.py').read_text()
    def assertOld(self):
        for n,t in self.old.items():self.assertEqual((self.app/n).read_text(),t,n)
        self.assertFalse((self.app/'added.py').exists())
        self.assertFalse(update.journal(self.app).exists())
    def test_apply_and_rollback(self):
        update.apply(*self.pack(self.new),root=self.app)
        self.assertEqual(self.code(),'V=2\n')
        self.assertFalse((self.app/'gone.py').exists())
        self.assertEqual((self.app/'config.json').read_text(),'{"mine":1}')
        update.rollback(self.app)
        self.assertOld()
        self.assertEqual((self.app/'state/weights.gguf').read_bytes(),b'weights')
        with self.assertRaises(ValueError):update.rollback(self.app)
    def test_crash_at_every_write_is_undone(self):
        archive=self.pack(self.new)
        real=update.put
        for stop in range(5):
            count=0
            def crash(path,data):
                nonlocal count
                if count==stop:raise KeyboardInterrupt
                count+=1
                real(path,data)
            with mock.patch.object(update,'put',crash),self.assertRaises(KeyboardInterrupt):
                update.apply(*archive,root=self.app)
            self.assertTrue(update.journal(self.app).exists())
            self.assertTrue(update.recover(self.app))
            self.assertOld()
    def test_broken_release_restored(self):
        rows=dict(self.new);rows['bootstrap.py']='raise SystemExit(3)\n'
        with self.assertRaisesRegex(RuntimeError,'Previous release restored'):update.apply(*self.pack(rows),root=self.app)
        self.assertOld()
    def test_rejects_bad_archives(self):
        p,_=self.pack(self.new)
        with self.assertRaisesRegex(ValueError,'checksum'):update.apply(p,'0'*64,root=self.app)
        for name in ('../evil.py','state/x.py','a/../../b.py'):
            with self.assertRaises(ValueError):update.apply(*self.pack({**self.new,name:'x=1'}),root=self.app)
        with self.assertRaisesRegex(ValueError,'differ'):update.apply(*self.pack({**self.new,'extra.py':'x=1'}),root=self.app)
        self.assertOld()

class SafeFiles(Case):
    def test_failed_write_keeps_old_and_damaged_state_falls_back(self):
        p=self.dir/'s.json'
        safeio.save_json(p,[1],backup=True);safeio.save_json(p,[2],backup=True)
        with mock.patch('os.replace',side_effect=OSError),self.assertRaises(OSError):safeio.write(p,'[3]')
        self.assertEqual(json.loads(p.read_text()),[2])
        self.assertEqual(sorted(x.name for x in self.dir.glob('*.tmp')),[])
        p.write_text('[2')
        self.assertEqual(safeio.load_json(p),[1])
        self.assertEqual(len(list(self.dir.glob('*corrupt*'))),1)
    def test_lock_excludes(self):
        with safeio.lock(self.dir/'l'),self.assertRaisesRegex(RuntimeError,'is running'):
            with safeio.lock(self.dir/'l'):pass
        with safeio.lock(self.dir/'l'):pass
if __name__=='__main__':unittest.main()
