"""Interactive, role-based installer. All downloads use pinned manifests."""
from pathlib import Path
import subprocess,sys,json,os,shutil
root=Path(__file__).resolve().parent
os.chdir(root)
def main():
    deep=json.loads(Path('deepseek.json').read_text())
    helpers=json.loads(Path('helpers.json').read_text())
    small=[helpers[x] for x in ('scout','coder','review')]
    team=small+[helpers['qwen4']]
    pair=[r for r in json.loads(Path('compact.json').read_text()).values() if r.get('tuned')]
    options=[
        ('Main PC | DeepSeek 671B',[deep],['download','deepseek']),
        ('Second PC | Three small assistants',small,['--helpers','small-download']),
        ('Second PC | Small assistants and Qwen4',team,['--helpers','download']),
        ('All five models on this PC',team+[deep],['--helpers','bundle']),
        ('Original automatic standalone model selection',[],['install']),
        ('Two Qwen 27B models without refusals | NVIDIA card with 12 GB or more',pair,['download','qwen27'])]
    destination=Path(os.getenv('FORGE_MODELS','state/models')).expanduser().resolve()
    print('Leviathan v9 | local setup\nModel directory',destination)
    for i,(name,rows,args) in enumerate(options,1):
        total=sum(f['size'] for r in rows for f in r['files'])
        print(i,name,('%.2f GB weights'%(total/1e9)) if total else 'size varies')
    choice=input('Select 1-6 or Enter to quit: ').strip()
    if choice not in ('1','2','3','4','5','6'):return
    label,rows,args=options[int(choice)-1]
    destination.mkdir(exist_ok=True,parents=True)
    missing=0
    for row in rows:
        for f in row['files']:
            p=destination/Path(f['rfilename']).name
            part=p.with_name(p.name+'.part')
            if p.is_file() and p.stat().st_size==f['size']:continue
            missing+=max(0,f['size']-(part.stat().st_size if part.is_file() else 0))
    if missing and shutil.disk_usage(destination).free<missing+(12 if deep in rows else 3)*1024**3:
        sys.exit('Insufficient storage for the selected pack and reserve.')
    return subprocess.call([sys.executable,'bootstrap.py',*args])
if __name__=='__main__':sys.exit(main())
