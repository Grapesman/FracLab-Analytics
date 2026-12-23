"""Run in a fresh Windows x64 checkout using CPython 3.12."""
from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

root = Path(__file__).resolve().parents[1]
out = root/'dist'/'FracLab'
py = out/'python'


def fetch(url, digest):
    target = root/'dist'/url.split('/')[-1]
    urllib.request.urlretrieve(url,target)
    if sha256(target.read_bytes()).hexdigest()!=digest:
        raise RuntimeError(f'Checksum mismatch: {target.name}')
    return target


def package():
    os.chdir(root)
    out.mkdir(parents=True)
    for folder in ('app','alembic'):
        shutil.copytree(folder,out/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copy('alembic.ini',out)
    (out/'windows').mkdir()
    shutil.copy('windows/launch.py',out/'windows')
    shutil.copy('windows/START.md',out)
    archive=fetch('https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip',
                  '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3')
    with zipfile.ZipFile(archive) as z:
        z.extractall(py)
    (py/'python312._pth').write_text('python312.zip\n.\npackages\n..\nimport site\n',encoding='ascii')
    subprocess.run([sys.executable,'-m','pip','install','--only-binary=:all:','--no-compile',
                    '--target',py/'packages','-r','requirements.txt'],check=True)
    pg=fetch('https://repo.maven.apache.org/maven2/io/zonky/test/postgres/embedded-postgres-binaries-windows-amd64/16.14.0/embedded-postgres-binaries-windows-amd64-16.14.0.jar',
             'ce225f9a5216efabaf63cb9e0f4e68eac25f2d071113263a48a193ae5f1f5925')
    with zipfile.ZipFile(pg) as z, z.open('postgres-windows-x86_64.txz') as raw:
        with tarfile.open(fileobj=raw,mode='r|xz') as t:
            t.extractall(out/'postgres',filter='data')
    tools=out/'tools'
    tools.mkdir()
    installed=Path(os.environ['ProgramFiles'])/'PostgreSQL'
    bins=[d/'bin' for d in installed.glob('*') if d.name.isdigit() and int(d.name)>=16 and (d/'bin/pg_dump.exe').exists()]
    if not bins:
        raise RuntimeError('PostgreSQL client tools 16+ required on builder')
    src=min(bins,key=lambda d:int(d.parent.name))
    for f in [src/'pg_dump.exe',src/'pg_restore.exe',*src.glob('*.dll')]:
        shutil.copy(f,tools)
    for f in src.parent.glob('*icense*'):
        if f.is_file():shutil.copy(f,tools)
    for exe in ['pg_dump.exe','pg_restore.exe']:
        subprocess.run([tools/exe,'--version'],check=True)
    compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([compiler,'/nologo','/target:exe','/platform:x64','/out:'+str(out/'FracLab.exe'),'windows/Launcher.cs'],check=True)
    subprocess.run([py/'python.exe','-B','-c',
        "from app.core.extended_demo import archive,NEW; from pathlib import Path; Path('DEMO.zip').write_bytes(archive(True,NEW))"],cwd=out,check=True)
    subprocess.run([out/'FracLab.exe','--smoke'],cwd=out,timeout=420,check=True)
    shutil.make_archive(str(root/'dist/FracLab-v0.7.23-Windows-x64'),'zip',out.parent,out.name)


if __name__=='__main__':
    package()
