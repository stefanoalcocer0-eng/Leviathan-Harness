"""Optional offline model bundle. Copies verified files only, with their license texts."""
import json,os,shutil
from pathlib import Path
import engine as e
import safeio

RECORDS=e.ROOT/'licenses'/'licenses.json'

def licensed(role):
    """The recorded license must cover the exact repository and revision pinned here."""
    name='deepseek' if role=='deepseek' else 'helper-'+role
    row=json.loads(RECORDS.read_text(encoding='utf8')).get(role)
    pin=e.catalog.get(name)
    if not row or not pin:raise ValueError('No license record for '+role)
    if row.get('redistributable') is not True:raise ValueError(role+' has no verified redistribution right')
    if (row['repo'],row['revision'],row['license'])!=(pin['repo'],pin['revision'],pin['license'] or row['license']):
        raise ValueError(role+' license was reviewed for a different revision')
    text=e.ROOT/row['text']
    if safeio.digest(text)!=row['text_sha256']:raise ValueError(role+' license text was altered')
    return name,row,text

def place(src,dst,sha):
    """Copy beside the target, hash what landed on disk, then rename."""
    tmp=dst.with_name(dst.name+'.copying')
    tmp.unlink(missing_ok=True)
    try:
        shutil.copyfile(src,tmp)
        safeio.sync_file(tmp)
        if safeio.digest(tmp)!=sha:raise ValueError('Checksum mismatch: '+src.name)
        safeio.replace(tmp,dst)
    finally:tmp.unlink(missing_ok=True)

def space(folder,need):
    if shutil.disk_usage(folder).free<need+e.G:raise OSError(f'Need {(need+e.G)/e.G:.1f} GiB free')

def create(out,roles):
    # All license and presence checks run before the first byte is copied.
    out=Path(out).resolve()
    items=[(r,*licensed(r)) for r in dict.fromkeys(roles)]
    if not items:raise ValueError('Choose at least one role')
    for _,name,_,_ in items:
        if not e.ready(name):raise ValueError('Download '+name+' first')
    if out.exists() and any(out.iterdir()):raise ValueError('Choose an empty bundle folder')
    out.mkdir(parents=True,exist_ok=True)
    space(out,sum(e.catalog[n]['size'] for _,n,_,_ in items))
    (out/'models').mkdir()
    (out/'licenses').mkdir()
    files=[]
    notice=['Leviathan offline model bundle. Each model keeps its own license.','']
    for role,name,row,text in items:
        license_name=role+'-LICENSE.txt'
        safeio.write(out/'licenses'/license_name,text.read_bytes())
        notice+=[role+': '+row['attribution'],f"  Source {row['repo']} at {row['revision']}",f"  {row['license']}, licenses/{license_name}",'']
        for p,f in zip(e.paths(name),e.catalog[name]['files']):
            e.message('Bundling '+p.name)
            place(p,out/'models'/p.name,f['lfs']['sha256'])
            files.append(dict(role=role,name=p.name,size=f['size'],sha256=f['lfs']['sha256']))
    safeio.write(out/'NOTICE.txt','\n'.join(notice))
    # Written last. A bundle without it is incomplete and will not install.
    safeio.save_json(out/'bundle.json',dict(format=1,files=files))
    e.message(f'Bundle ready in {out}. The CUDA runtime is not included.')

def install(src):
    """Only files pinned by this release are accepted, whatever the bundle claims."""
    src=Path(src).resolve()
    try:listed=json.loads((src/'bundle.json').read_text(encoding='utf8'))
    except FileNotFoundError:raise ValueError('Incomplete bundle, no bundle.json') from None
    if listed.get('format')!=1:raise ValueError('Unknown bundle format')
    todo=[]
    for role in dict.fromkeys(f['role'] for f in listed['files']):
        name,_,_=licensed(role)
        if not (src/'licenses'/(role+'-LICENSE.txt')).is_file():raise ValueError('License text missing for '+role)
        for p,f in zip(e.paths(name),e.catalog[name]['files']):todo.append((src/'models'/p.name,p,f))
    missing=[]
    for s,p,f in todo:
        if s.is_symlink() or not s.is_file() or s.stat().st_size!=f['size']:raise ValueError('Bundle file missing or wrong size: '+s.name)
        if p.exists():
            if p.stat().st_size!=f['size'] or safeio.digest(p)!=f['lfs']['sha256']:
                raise ValueError('Existing file differs. Move it aside first: '+str(p))
            e.receipt(p,f['lfs']['sha256'])
        else:missing.append((s,p,f))
    space(e.MODELS,sum(f['size'] for *_,f in missing))
    for s,p,f in missing:
        with safeio.lock(p.with_name(p.name+'.lock'),label='Another download of '+p.name):
            e.message('Installing '+p.name)
            if not p.exists():place(s,p,f['lfs']['sha256'])
            e.receipt(p,f['lfs']['sha256'])
    e.message(f'Offline bundle installed. {len(missing)} files copied.')
