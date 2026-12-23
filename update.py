"""Install or roll back a source release. Weights, projects and config.json are never touched.

python update.py apply NEW.zip SHA256
python update.py rollback
"""
import json,os,shutil,subprocess,sys,zipfile
from pathlib import Path,PurePosixPath
import safeio

ROOT=Path(__file__).resolve().parent
KEEP={'config.json'}
LIMIT=2_000_000

def store(root):return Path(root)/'state'/'releases'
def journal(root):return store(root)/'journal.json'

def valid(name):
    p=PurePosixPath(name)
    if (not name or p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name or str(p)!=name
            or p.parts[0] in ('state','.git','.venv','vendor')):
        raise ValueError('Unsafe release path '+name)
    return name

def manifest(root):
    path=Path(root)/'source-files.json'
    return [valid(n) for n in json.loads(path.read_text())] if path.exists() else []

def snapshot(root,extra=()):
    """Copy the running release aside, including the list of files that did not exist."""
    root=Path(root)
    names=sorted(set(manifest(root))|set(extra))
    data={n:safeio.digest(root/n) if (root/n).is_file() else None for n in names}
    base=store(root)
    base.mkdir(parents=True,exist_ok=True)
    ident='r'+str(1+max([int(p.name[1:]) for p in base.glob('r[0-9]*') if p.name[1:].isdigit()],default=0))
    dest=base/ident
    tmp=base/('.tmp-'+ident)
    shutil.rmtree(tmp,ignore_errors=True)
    for n,sha in data.items():
        if sha is None:continue
        (tmp/n).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/n,tmp/n)
        safeio.sync_file(tmp/n)
        if safeio.digest(tmp/n)!=sha:raise OSError('Snapshot mismatch '+n)
    tmp.mkdir(exist_ok=True)
    safeio.save_json(tmp/'files.sha256.json',data)
    os.replace(tmp,dest)
    safeio.sync_dir(base)
    return ident

def restore(root,ident):
    root=Path(root)
    src=store(root)/ident
    data=json.loads((src/'files.sha256.json').read_text())
    for n,sha in data.items(): # Verify everything before touching anything.
        valid(n)
        if sha is not None and safeio.digest(src/n)!=sha:raise ValueError('Snapshot damaged: '+n)
    for n,sha in data.items():
        if n in KEEP:continue
        if sha is None:(root/n).unlink(missing_ok=True)
        elif not (root/n).is_file() or safeio.digest(root/n)!=sha:put(root/n,(src/n).read_bytes())

def put(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    safeio.write(path,data)
    if os.name!='nt' and path.suffix=='.sh':path.chmod(0o755)

def recover(root=ROOT):
    """Called on every start. An interrupted update is undone before any code runs."""
    path=journal(root)
    if not path.exists():return False
    with safeio.lock(Path(root)/'state'/'install.lock',wait=60):
        if not path.exists():return False
        ident=json.loads(path.read_text())['snapshot']
        restore(root,ident)
        path.unlink()
        safeio.sync_dir(path.parent)
    print('Interrupted update rolled back to',ident,flush=True)
    return True

def read_release(archive,sha):
    if safeio.digest(archive)!=sha.lower():raise ValueError('Release checksum does not match')
    with zipfile.ZipFile(archive) as z:
        rows={}
        for info in z.infolist():
            if info.is_dir():continue
            top,_,name=info.filename.partition('/')
            if top!='Leviathan' or info.file_size>LIMIT:raise ValueError('Unexpected entry '+info.filename)
            rows[valid(name)]=z.read(info)
    if set(json.loads(rows.get('source-files.json','null')) or ())!=set(rows):
        raise ValueError('Release contents differ from its source-files.json')
    for name,data in rows.items():
        if name.endswith('.py'):compile(data,name,'exec')
    return rows

def apply(archive,sha,root=ROOT):
    root=Path(root)
    recover(root)
    rows=read_release(archive,sha)
    with safeio.lock(root/'state'/'install.lock'):
        old=manifest(root)
        ident=snapshot(root,rows)
        safeio.save_json(journal(root),dict(snapshot=ident))
        # Recovery code changes last, so any earlier crash is undone by the old copy.
        core=('safeio.py','update.py','bootstrap.py')
        for name,data in sorted(rows.items(),key=lambda r:(r[0] in core,r[0])):
            if name in KEEP and (root/name).exists():continue
            put(root/name,data)
        for name in set(old)-set(rows)-KEEP:(root/name).unlink(missing_ok=True)
        # Import check in a separate process before the update becomes permanent.
        ok=subprocess.call([sys.executable,'-c','import bootstrap,safeio,update'],cwd=root)==0
        if ok:
            safeio.save_json(store(root)/'current.json',dict(previous=ident,archive_sha256=sha.lower()))
        else:restore(root,ident)
        journal(root).unlink()
        safeio.sync_dir(store(root))
    if not ok:raise RuntimeError('New release failed its start check. Previous release restored.')
    print('Updated. Undo with: python update.py rollback')
    return ident

def rollback(root=ROOT):
    root=Path(root)
    recover(root)
    current=safeio.load_json(store(root)/'current.json')
    if not current or not current.get('previous'):raise ValueError('No earlier release to restore')
    with safeio.lock(root/'state'/'install.lock'):
        safeio.save_json(journal(root),dict(snapshot=current['previous']))
        restore(root,current['previous'])
        safeio.save_json(store(root)/'current.json',dict(previous=None))
        journal(root).unlink()
        safeio.sync_dir(store(root))
    print('Restored',current['previous'])

if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='apply':apply(Path(sys.argv[2]),sys.argv[3])
    elif sys.argv[1:]==['rollback']:rollback()
    else:sys.exit(__doc__)
