"""Launch with stock x64 Python 3.12 or newer."""
import os, sys, subprocess, venv
from pathlib import Path
import safeio

ROOT=Path(__file__).resolve().parent
VENV=ROOT/'.venv'
PY=VENV/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
MARK=VENV/'.leviathan-ok'
LOCKFILE=ROOT/'requirements.lock'

def healthy():
    """The marker is written last, so an interrupted setup is never mistaken for a finished one."""
    try:return PY.exists() and MARK.read_text().strip()==safeio.digest(LOCKFILE)
    except OSError:return False

def install():
    args=[PY,'-m','pip','install','--disable-pip-version-check','--require-hashes','--only-binary=:all:','--no-deps','-r',LOCKFILE]
    wheels=ROOT/'vendor'/'wheels'
    if wheels.is_dir():args+=['--no-index','--find-links',wheels]
    return subprocess.call(list(map(str,args)))==0

def ensure():
    if healthy():return
    with safeio.lock(ROOT/'state'/'install.lock',wait=600):
        if healthy():return
        # Reuse a complete environment. Rebuild one that lacks a working pip.
        if not (PY.exists() and subprocess.call([str(PY),'-m','pip','--version'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)==0):
            print('Preparing the Python environment',flush=True)
            venv.EnvBuilder(with_pip=True,clear=True).create(VENV)
        if not install():
            sys.exit('Dependency install failed. Nothing was marked complete. Check the connection, or add vendor/wheels, and rerun.')
        safeio.write(MARK,safeio.digest(LOCKFILE)+'\n')

if __name__=='__main__':
    os.chdir(ROOT)
    if sys.version_info < (3,12) or sys.maxsize < 2**32:
        sys.exit("Install 64-bit Python 3.12 or newer.")
    import update
    update.recover()
    ensure()
    sys.exit(subprocess.call([str(PY),"forge.py",*sys.argv[1:]]))
