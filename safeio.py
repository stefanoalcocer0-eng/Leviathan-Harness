"""Crash-safe files and installer locks. Standard library only, safe before the venv exists."""
import contextlib,hashlib,json,os,secrets,time
from pathlib import Path

def digest(path):
    with Path(path).open('rb') as src:return hashlib.file_digest(src,'sha256').hexdigest()

def sync_dir(path):
    if os.name=='nt':return
    fd=os.open(path,os.O_RDONLY)
    try:os.fsync(fd)
    except OSError:pass # Some network filesystems reject directory fsync.
    finally:os.close(fd)

def sync_file(path):
    with Path(path).open('r+b') as f:os.fsync(f.fileno())

def replace(src,dst):
    """Atomic rename. Windows virus scanners can briefly hold either name open."""
    for attempt in range(6):
        try:
            os.replace(src,dst)
            break
        except PermissionError:
            if os.name!='nt' or attempt==5:raise
            time.sleep(.05*2**attempt)
    sync_dir(Path(dst).parent)

def write(path,data):
    """Readers see the old bytes or the new bytes, never a mixture."""
    path=Path(path)
    if isinstance(data,str):data=data.encode('utf8')
    tmp=path.with_name(f'.{path.name}.{secrets.token_hex(6)}.tmp')
    try:
        with tmp.open('xb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def save_json(path,value,backup=False):
    """Optionally keep the previous good version as .bak for load_json."""
    path=Path(path)
    if backup and path.exists():
        try:
            prior=path.read_bytes()
            json.loads(prior)
            write(path.with_name(path.name+'.bak'),prior)
        except (OSError,ValueError):pass
    write(path,json.dumps(value,indent=2))

def load_json(path,default=None):
    """Quarantine damaged state, then fall back to .bak, then to the default."""
    path=Path(path)
    for candidate in (path,path.with_name(path.name+'.bak')):
        try:return json.loads(candidate.read_text(encoding='utf8'))
        except FileNotFoundError:continue
        except (ValueError,UnicodeDecodeError):
            bad=candidate.with_name(candidate.name+'.corrupt-'+secrets.token_hex(3))
            with contextlib.suppress(OSError):os.replace(candidate,bad)
            print('Damaged state moved to',bad.name,flush=True)
    return default

@contextlib.contextmanager
def lock(path,wait=0,label='Another Leviathan installer or updater'):
    """OS-held lock. A crash or SIGKILL releases it, so there are no stale locks."""
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    f=path.open('a+b')
    deadline=time.monotonic()+wait
    try:
        while True:
            try:
                if os.name=='nt':
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()>=deadline:raise RuntimeError(label+' is running. Wait for it to finish.') from None
                time.sleep(.2)
        try:yield
        finally:
            if os.name=='nt':
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)
    finally:f.close()
