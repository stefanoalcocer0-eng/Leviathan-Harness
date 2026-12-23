"""Loopback mocks. No model, runtime or internet access is used by any test."""
import hashlib,http.server,os,re,shutil,sys,tempfile,threading,time,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import engine as e

def sha(data):return hashlib.sha256(data).hexdigest()

class Files(http.server.BaseHTTPRequestHandler):
    """Small file server with switchable faults."""
    def log_message(self,*a):pass
    def do_GET(self):
        s=self.server
        s.hits+=1
        data=s.data
        match=re.match(r'bytes=(\d+)-',self.headers.get('Range',''))
        start=int(match[1]) if match and not s.ignore_range else 0
        body=data[start:]
        self.send_response(206 if match and not s.ignore_range else 200)
        if match and not s.ignore_range:self.send_header('Content-Range',f'bytes {start}-{len(data)-1}/{len(data)}')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        if s.cut and s.hits==1:body=body[:s.cut]
        try:
            for i in range(0,len(body),65536):
                self.wfile.write(body[i:i+65536])
                if s.delay:time.sleep(s.delay)
        except OSError:pass
        self.close_connection=True

def serve(data,**faults):
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Files)
    server.data=data
    server.hits=0
    for k in ('ignore_range','cut','delay'):setattr(server,k,faults.get(k,0))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server,f'http://127.0.0.1:{server.server_port}/f'

class Case(unittest.TestCase):
    """Redirects all engine state to a throwaway folder."""
    def setUp(self):
        self.dir=Path(tempfile.mkdtemp(prefix='leviathan-test-')).resolve()
        self.addCleanup(shutil.rmtree,self.dir,True)
        (self.dir/'state').mkdir()
        (self.dir/'models').mkdir()
        for patch in (mock.patch.object(e,'STATE',self.dir/'state'),mock.patch.object(e,'MODELS',self.dir/'models'),
                      mock.patch.object(e,'RECEIPTS',self.dir/'state/verified.json'),mock.patch.object(e,'message',lambda s:None),
                      mock.patch.dict(os.environ,{'no_proxy':'127.0.0.1','NO_PROXY':'127.0.0.1'})):
            patch.start()
            self.addCleanup(patch.stop)
    def model(self,name,data,filename='tiny.gguf',**extra):
        """Swap the catalog's files for tiny fakes while keeping repository pins."""
        row=dict(e.catalog[name],files=[dict(rfilename=filename,size=len(data),lfs=dict(sha256=sha(data)))],size=len(data),**extra)
        patch=mock.patch.dict(e.catalog,{name:row})
        patch.start()
        self.addCleanup(patch.stop)
        return e.MODELS/filename

def localbox(files,cmd,*a):
    """Really executes the tests' own sample code in a temporary folder. Never used for model output."""
    import subprocess
    with tempfile.TemporaryDirectory() as d:
        for k,v in files.items():
            p=Path(d,k);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(v,encoding='utf8')
        r=subprocess.run([sys.executable,*cmd.split()[1:]],cwd=d,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=60)
        return r.returncode,r.stdout
