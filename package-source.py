"""Build an allowlisted source-only archive. Run from a clean source tree."""
import json,hashlib,zipfile
from pathlib import Path
root=Path(__file__).resolve().parent
out=root.parent/'Leviathan-v9-Source.zip'
names=json.loads((root/'source-files.json').read_text())
with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as z:
    for name in names:
        path=root/name
        if (path.resolve()!=path or not path.is_relative_to(root) or path.stat().st_size>2000000
                or path.relative_to(root).parts[0] in ('state','.git','.venv')
                or path.suffix in ('.gguf','.safetensors','.pem','.key','.part','.log','.zip','.pyc')
                or path.name.startswith('.env')):
            raise ValueError(name)
        data=path.read_bytes()
        if path.suffix not in ('.woff2','.jpg'):data.decode('utf8')
        info=zipfile.ZipInfo('Leviathan/'+name)
        info.create_system=3
        info.external_attr=(0o100755 if name.endswith('.sh') else 0o100644)<<16
        z.writestr(info,data,compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
    assert len(z.namelist())==len(set(names))
out.with_suffix('.zip.sha256').write_text(hashlib.sha256(out.read_bytes()).hexdigest()+'  '+out.name+'\n')
print(out,len(names),out.stat().st_size)
