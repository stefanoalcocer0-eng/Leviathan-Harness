"""Loopback-only console, model manager and launcher."""
import argparse, json, logging, os, secrets, subprocess, sys, threading, time, webbrowser
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import engine as e, studio as st, bench, deep, edits, providers

token=secrets.token_urlsafe(32)
launch=secrets.token_urlsafe(32) # Single use. Other local accounts can reach loopback too.
cookie=secrets.token_urlsafe(32)
origin='http://127.0.0.1:17841'
modes=['Balanced','Intelligence','Extreme','Fast','Low memory','Autonomous','Council','Research']
selected='auto'
profile='stream'
settings_file=e.STATE/'profiles.json'
def choose(k,mode):
    if k=='auto':
        if settings_file.exists():
            s=(e.safeio.load_json(settings_file,{}) or {}).get(mode)
            if s and s['name']!='deepseek' and e.ready(s['name']):return s
        k=e.select(mode,True)
    if k=='deepseek' and not e.ready(k):raise RuntimeError('Use Download-671B first. Four verified shards required.')
    s=e.settings(k,profile if k=='deepseek' else mode)
    if k=='deepseek':return s
    import measure
    return measure.apply(s)

asked={} # The one open question, if any.
def ask_owner(emit,wait=900):
    """Build a callback that shows a question in the console and waits for the answer."""
    def ask(question,read):
        number=secrets.token_hex(8)
        asked.clear()
        asked.update(id=number,event=threading.Event(),reply=None,read=read,count=len(question['options']))
        emit('ask',dict(question,id=number))
        end=time.monotonic()+wait
        ping=0
        try:
            while not asked['event'].wait(.25):
                if e.cancel.is_set():raise InterruptedError('Stopped')
                if time.monotonic()>end:return None
                ping+=1
                if ping%40==0:emit('waiting',number) # Fails if the browser went away.
            return asked['reply']
        finally:
            asked.clear()
            emit('asked',number)
    return ask

def answer_owner(d):
    if not asked or d.get('id')!=asked['id']:raise ValueError('That question is no longer open.')
    kind=d.get('kind')
    if kind=='pick':
        if type(d.get('value')) is not int or not 0<=d['value']<asked['count']:raise ValueError('Unknown option')
        reply=('pick',d['value'])
    elif kind=='typed':reply=('typed',asked['read'](str(d.get('value',''))[:500]))
    elif kind=='none':reply=('none',None)
    elif kind=='skip':reply=None
    else:raise ValueError('Unknown answer')
    asked['reply']=reply
    asked['event'].set()

def load(k,mode):
    if k.startswith(providers.PREFIX):return providers.use(k,mode)
    if e.proc and e.proc.poll() is None:
        if k==e.active['name'] and (k=='deepseek' or mode==e.active.get('mode')):return
        if k=='auto' and e.active.get('auto') and mode==e.active.get('mode'):return
        e.stop()
    if k=='deepseek' and e.nvidia_uuid:
        import gpu671
        return gpu671.launch(e,deep,profile,mode)
    s=choose(k,mode)
    s.update(mode=mode,auto=k=='auto')
    e.start(s)

def choice():
    """The AI the console should have selected when it opens."""
    last=providers.saved().get('last','')
    try:usable=last.startswith(providers.PREFIX) and (providers.split(last)[0] in providers.SERVERS or providers.split(last)[0] in providers.saved().get('allowed',[]))
    except ValueError:usable=False
    return last if selected=='auto' and usable else selected

def status():
    running=e.active.get('provider') or e.proc and e.proc.poll() is None
    return dict(choice=choice(),hardware=e.hardware(),state=e.status,model=e.active if running else {},busy=e.lock.locked(),
                modes=modes,selected=selected,team=e.cfg.get('team',False),fast_session=e.cfg.get('speed_session',False),projects=sorted(p.name for p in st.projects.iterdir() if p.is_dir()),
                models={k:round(v['size']/1e9,2) for k,v in e.catalog.items() if not k.startswith('helper-') and e.ready(k)},
                trials=[{k:r.get(k) for k in ('config','first','score','speed','error','system_used_gib','vram_used_mib')} for r in bench.rows()[:25]])

class Console(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def allowed(self):
        return self.headers.get('Host')=='127.0.0.1:17841' and self.headers.get('Origin',origin)==origin
    def headers_out(self,mime):
        self.send_response(200)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
    def do_GET(self):
        global launch
        if not self.allowed():return self.send_error(404)
        url=urlsplit(self.path)
        if url.path=='/type.woff2': # A public typeface, so it needs no session.
            data=(e.ROOT/'ui/type.woff2').read_bytes()
            self.send_response(200)
            for k,v in (('Content-Type','font/woff2'),('Content-Length',str(len(data))),('Cache-Control','max-age=86400'),('X-Content-Type-Options','nosniff')):self.send_header(k,v)
            self.end_headers()
            return self.wfile.write(data)
        if url.path!='/':return self.send_error(404)
        offered=parse_qs(url.query).get('key',[''])[0]
        if launch and secrets.compare_digest(offered.encode(),launch.encode()):
            launch=None
            self.send_response(303)
            self.send_header('Set-Cookie','leviathan='+cookie+'; HttpOnly; SameSite=Strict; Path=/')
            self.send_header('Location','/')
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()
            return
        try:jar=SimpleCookie(self.headers.get('Cookie',''))
        except CookieError:jar={}
        held=jar['leviathan'].value if 'leviathan' in jar else ''
        if not secrets.compare_digest(held.encode(),cookie.encode()):
            return self.send_error(403,'Open the console link printed in the terminal')
        self.headers_out('text/html')
        page=(e.ROOT/'console.html').read_text(encoding='utf8').replace('/*OCEAN*/',(e.ROOT/'ui/ocean.js').read_text(encoding='utf8'))
        self.wfile.write(page.replace('TOKEN_HERE',token).encode())
    def do_POST(self):
        if not self.allowed() or self.path!='/action' or self.headers.get('X-Forge')!=token:return self.send_error(403)
        size=int(self.headers.get('Content-Length','0'))
        if not 0<size<=8000000:return self.send_error(413)
        self.headers_out('application/x-ndjson')
        def emit(event,data):
            self.wfile.write((json.dumps([event,data])+'\n').encode())
            self.wfile.flush()
        try:
            d=json.loads(self.rfile.read(size))
            op=d['op']
            if op=='status':return emit('status',status())
            if op in ('providers','connect','disconnect','signin','members'):
                if op=='connect':providers.allow(d['name'])
                elif op=='disconnect':providers.disconnect(d['name'])
                elif op=='members':providers.council(d['names'])
                elif op=='signin':
                    typed=providers.signin(d['name'])
                    return emit('signin',dict(name=d['name'],command=typed))
                return emit('providers',dict(rows=providers.found(),council=providers.council()))
            if op=='interrupt':
                if providers.interrupt() or e.streaming.interrupt():
                    return emit('log','Cancellation requested. Model remains loaded.')
                return emit('log','No active generation. Use Stop & unload to interrupt loading or a sandbox task.')
            if op=='answer':
                answer_owner(d)
                return emit('log','Answer received')
            if op=='stop':
                e.cancel.set()
                e.stop()
                e.message('Stopped')
                return emit('log','Inference unloaded')
            if not e.lock.acquire(False):raise RuntimeError('Busy. Wait or stop the current task.')
            try:
                e.cancel.clear()
                name=d.get('project','scratch')
                root=st.project(name)
                k=d.get('model','auto')
                mode=d.get('mode','Balanced')
                if op=='load':load(k,mode)
                elif op=='tune':bench.tune(emit)
                elif op=='chat' and mode=='Council':
                    import council
                    council.run(name,d['goal'],emit,lambda:load('deepseek','Autonomous'),ask_owner(emit))
                elif op=='chat':
                    load(k,mode)
                    providers.remember(k)
                    if mode=='Autonomous' and e.active.get('tools'):
                        import agent
                        agent.run(name,d['goal'],emit)
                    else:st.talk(name,d['goal'],mode=='Autonomous',emit)
                elif op=='files':
                    emit('files',sorted(st.scan(root)))
                    emit('history',st.history(name))
                elif op=='read':emit('file',st.scan(root)[d['file']])
                elif op=='save':
                    before=st.scan(root)
                    changes=d['changes']
                    if 'versions' in d and d['versions']!=edits.versions(before,changes):
                        raise ValueError('Project files changed after staging. Review the latest files before editing again.')
                    for path,text in changes.items():
                        p=st.path(root,path)
                        if p.exists() and path not in before:raise ValueError('Excluded file')
                        st.check(text)
                    import council
                    extra=council.approved(name,before,changes,d.get('picked'))
                    if any(st.path(root,k).exists() for k in extra):raise ValueError('Excluded file')
                    emit('diff',st.diff(before,{**changes,**extra}))
                    st.save(root,{**changes,**extra})
                    if extra:emit('log','Added your approved tests in '+', '.join(extra))
                    emit('log','Saved to '+str(root))
                    import learn
                    if learn.applied(changes):emit('log','Saved and kept as a solved example. Turn this off with "learn" in config.json.')
                elif op=='run':
                    code,out=st.sandbox(st.scan(root),e.cfg['test_command'])
                    emit('log',f'Exit {code}\n'+out)
                elif op=='search':
                    emit('log',st.retrieve(st.scan(root),d['goal'],6000))
                else:raise ValueError('Unknown action')
            finally:e.lock.release()
        except (BrokenPipeError,ConnectionResetError):pass
        except InterruptedError as err:emit('log',str(err))
        except Exception as err:
            logging.exception('Console action failed')
            emit('error',str(err))

def missing():
    """Tuned models this computer should have, does not have yet, and has disk space for."""
    h=e.hardware()
    room=h['disk']-3
    out=[]
    for k in e.tuned(h):
        size=e.catalog[k]['size']/e.G
        if not e.ready(k) and size<room:
            out.append(k)
            room-=size
    return out

def fetch_rest(names):
    """Download in the background while the console is in use. Partial files resume at the next start."""
    try:
        for k in names:e.download(k)
    except InterruptedError:e.message('Qwen download paused. It continues at the next start.')
    except Exception as err:
        logging.exception('Background download failed')
        e.message('Qwen download stopped: '+str(err)[:160]+'. It continues at the next start.')

def bring(usable):
    """Fetch the two Qwen 27B models. Waits for the first only when nothing else could answer."""
    names=missing()
    if not names:return
    print(f"Downloading {len(names)} Qwen 27B model(s), {sum(e.catalog[k]['size'] for k in names)/1e9:.1f} GB in total. "
          'Their built-in refusals were removed by third parties. To skip this, set "qwen27" to false in config.json.',flush=True)
    if not usable():
        try:e.download(names[0])
        except (OSError,ValueError) as err:return print('Qwen 27B download failed:',err)
        names=names[1:]
    if names:threading.Thread(target=fetch_rest,args=(names,),daemon=True).start()

def install(k):
    h=e.hardware()
    if k=='auto':
        pair=missing()
        if pair:
            e.runtime(True)
            for k in pair:e.download(k)
            return pair[0]
        k=e.select()
    e.runtime(not e.cfg['cpu_only'] and h['available']>e.cfg['reserve_vram_mib']+768)
    e.download(k)
    return k

def main():
    global selected,profile
    logging.basicConfig(filename=e.STATE/'errors.log',level=logging.ERROR)
    parser=argparse.ArgumentParser()
    parser.add_argument('action',nargs='?',default='serve',choices=['install','download','serve','list','info','report','tune','full','import','plan','trace','experimental','docker','measure','verify','bundle','unbundle','learned','forget'])
    parser.add_argument('name',nargs='?',default='auto')
    parser.add_argument('--calibrate',nargs=3,metavar=('TRAIN','HOLDOUT','MIB'))
    parser.add_argument('--profile',choices=['stream','mapped','reference','cpu'],default='stream')
    parser.add_argument('--ceiling',type=float,metavar='SSD_GB_S')
    parser.add_argument('--helpers',choices=['download','bundle','small','large','team','small-download'])
    parser.add_argument('--peer',choices=['layers','hybrid','draft'])
    parser.add_argument('--lab',choices=['tune','use','inspect','native'])
    parser.add_argument('--target',choices=['control','capture','renewal'])
    parser.add_argument('--speed',choices=['compare','use'])
    parser.add_argument('--nvidia',action='store_true')
    parser.add_argument('--roles',default='scout,coder,review',help='bundle contents')
    parser.add_argument('--no-browser',action='store_true')
    a=parser.parse_args()
    if a.helpers:
        if a.helpers in ('download','bundle','small-download'):
            names=['helper-scout','helper-coder','helper-review']
            if a.helpers!='small-download':names.append('helper-qwen4')
            if a.helpers=='bundle':names.append('deepseek')
            for model in names:e.download(model)
            h=e.hardware()
            e.runtime(not e.cfg['cpu_only'] and h['available']>e.cfg['reserve_vram_mib']+768)
            return
        if not os.getenv('LEVIATHAN_AGENT_KEY'):
            import getpass
            os.environ['LEVIATHAN_AGENT_KEY']=getpass.getpass('Shared helper key (input is hidden): ')
        if a.helpers!='team':
            import helperhost
            return helperhost.run(a.helpers)
        import advisors
        advisors.secret()
        e.cfg['team']=True
        a.name='deepseek'
        a.nvidia=True
    if a.ceiling is not None:
        import ceiling
        return ceiling.main(a.name,a.ceiling)
    if a.calibrate:
        import routing
        train,holdout,mib=a.calibrate
        return routing.calibrate(Path(train),Path(holdout),int(mib))
    selected=a.name
    profile=a.profile
    if a.peer or a.lab:
        if a.speed or a.target or (profile!='stream' and not (a.lab=='native' and profile=='mapped')) or (a.peer and a.lab):
            parser.error('Choose one experiment with the stream profile')
        if a.lab=='inspect':
            import lab
            return lab.inspect_weights()
        a.action='experimental' if a.peer or a.lab=='native' else 'serve'
        a.nvidia=True
        if a.peer:
            e.cfg['peer']=a.peer
            e.cfg['deepseek'].update(draft_tokens=0,trace=False,routing_plan=False)
        if a.lab=='native':
            e.cfg['deepseek'].update(renewal=True,ready_first=True,routing_plan=True)
            if not e.cfg['deepseek']['trace']:
                e.cfg['deepseek']['draft_tokens']=min(4,e.cfg['deepseek']['microbatch']-1)
            e.cfg['native_v8']=True
    if a.target:
        if a.speed or profile!='stream' or (a.target=='renewal' and a.action!='experimental'):
            parser.error('Use stream without --speed. Renewal requires experimental.')
        a.nvidia=True
    if a.speed:
        if a.action!='serve' or profile!='stream':
            parser.error('Speed options require the stock stream profile')
        a.nvidia=True
    if a.nvidia:
        if a.action not in ('serve','experimental') or profile=='cpu' or selected not in ('deepseek','auto'):
            parser.error('--nvidia requires serve or experimental with the 671B GPU profile')
        import gpu671
        gpu671.configure(e)
        selected='deepseek'
    if a.speed:
        import speed671
        if a.speed=='compare':
            with ThreadingHTTPServer(('127.0.0.1',17841),Console):
                return speed671.tune()
        speed671.apply()
        e.cfg['speed_session']=True
    if a.action=='report':return deep.summary()
    if a.action=='info':return print(json.dumps(e.hardware(),indent=2))
    if a.action=='list':
        for k,r in e.catalog.items():print(k,round(r['size']/1e9,3),'GB',r['repo'],r['license'],'installed' if e.ready(k) else '')
        return
    if a.action=='verify':
        names=[k for k in e.catalog if e.ready(k)] if a.name=='auto' else [a.name]
        if not names:raise SystemExit('No complete models installed')
        if any(k not in e.catalog for k in names):raise SystemExit('Unknown model. Use list.')
        return sys.exit(0 if all([e.verify(k) for k in names]) else 1)
    if a.action=='learned':
        import learn
        path=e.STATE/'learned'
        return print(json.dumps(learn.export(path)),'solved tasks written to',path.with_name('learned-train.jsonl'),'and',path.with_name('learned-heldout.jsonl'))
    if a.action=='forget':
        import learn
        learn.forget()
        return print('Solved-task records deleted. Files you exported are not touched.')
    if a.action=='measure':
        import measure
        return measure.run(a.name if a.name!='auto' else e.select(installed=True))
    if a.action=='bundle':
        import bundle
        return bundle.create(Path(a.name if a.name!='auto' else 'leviathan-bundle'),a.roles.split(','))
    if a.action=='unbundle':
        import bundle
        return bundle.install(Path(a.name if a.name!='auto' else 'leviathan-bundle'))
    if a.action=='docker':return subprocess.check_call(['docker','pull',e.cfg['test_image']])
    if a.action=='import':
        src=Path(a.name).resolve(strict=True)
        if not src.is_dir() or e.ROOT.is_relative_to(src) or src.is_relative_to(e.STATE):raise ValueError('Choose a separate project directory')
        dest=st.project(src.name)
        if any(dest.iterdir()):raise ValueError('Project exists, refusing to overwrite')
        st.save(dest,st.scan(src))
        return print('Imported to',dest)
    if a.action=='download':
        if a.name=='qwen27':
            for k in e.catalog:
                if e.catalog[k].get('tuned'):e.download(k)
            return
        k=a.name if a.name!='auto' else e.select()
        e.download(k)
        if k=='deepseek':
            h=e.hardware()
            e.runtime(not e.cfg['cpu_only'] and h['available']>e.cfg['reserve_vram_mib']+768)
        return
    if a.action=='install':install(a.name);return
    if a.action=='plan':deep.plan(e.hardware(),profile);return
    if a.action=='trace':
        from replay import report
        return report(Path(a.name) if a.name!='auto' else max(e.STATE.glob('routing-*.mct'),key=lambda x:x.stat().st_mtime))
    if a.action in ('tune','full'):return bench.tune(lambda *a:print(*a,flush=True),a.action=='full')
    if a.action=='experimental':
        e.cfg['server_path']=(e.STATE/'experimental-server.txt').read_text(encoding='utf8').strip()
        e.cfg['custom_671']=True
        selected='deepseek'
    with ThreadingHTTPServer(('127.0.0.1',17841),Console) as server:
        if a.lab in ('tune','use'):
            import lab
            if a.lab=='tune':return lab.tune()
            lab.apply()
        if a.target:
            import five
            return five.run(a.target)
        def local():return any(e.ready(k) for k in e.catalog if k!='deepseek' and not k.startswith('helper-'))
        if selected=='auto':bring(lambda:local() or e.ready('deepseek') or any(r['state']=='ready' and (r['kind']=='account' or r['models']) for r in providers.found()))
        if selected=='auto' and not local():
            if e.ready('deepseek'):selected='deepseek'
            elif any(r['state']=='ready' and (r['kind']=='account' or r['models']) for r in providers.found()):
                print('No model downloaded: an AI app on this computer can answer instead. Pick it in the console.')
            else:selected=install('auto')
        if selected!='auto' and not e.ready(selected):
            if selected=='deepseek':raise SystemExit('Run Download-671B first. No automatic 185 GB transfer.')
            install(selected)
        if selected=='deepseek':
            print('Experimental 671B. Close other apps. Stop if storage stalls. Profile:',profile)
        address=origin+'/?key='+launch
        print('Console (single-use link)',address,'\nLocal API',e.api+'/v1','\nSession bearer key',e.key,flush=True)
        if not a.no_browser:webbrowser.open(address)
        try:server.serve_forever()
        except KeyboardInterrupt:e.cancel.set();e.stop()

if __name__=='__main__':main()
