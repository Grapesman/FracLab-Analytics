"""Run in a fresh Windows x64 checkout using CPython 3.12."""
from hashlib import file_digest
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
    with target.open('rb') as stream:
        actual = file_digest(stream, 'sha256').hexdigest()
    if actual != digest:
        raise RuntimeError(f'Checksum mismatch: {target.name}')
    return target


def extract_clients(archive, tools):
    # Keep the backup tools independent of software installed on the runner.
    tools.mkdir()
    with zipfile.ZipFile(archive) as z:
        names=['pgsql/bin/pg_dump.exe','pgsql/bin/pg_restore.exe',
               'pgsql/commandlinetools_3rd_party_licenses.txt','pgsql/server_license.txt']
        names.extend(n for n in z.namelist() if Path(n).parent.as_posix()=='pgsql/bin'
                     and n.lower().endswith('.dll'))
        for name in names:
            with z.open(name) as source, (tools/Path(name).name).open('wb') as dest:
                shutil.copyfileobj(source,dest)


def package():
    os.chdir(root)
    out.mkdir(parents=True)
    for folder in ('app','alembic'):
        shutil.copytree(folder,out/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copy('alembic.ini',out)
    (out/'windows').mkdir()
    shutil.copy('windows/launch.py',out/'windows')
    shutil.copy('windows/START.md',out)

    archive=fetch(
        'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip',
        '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3'
    )

    with zipfile.ZipFile(archive) as z:
        z.extractall(py)

    (py/'python312._pth').write_text(
        'python312.zip\n.\npackages\n..\nimport site\n',
        encoding='ascii'
    )

    subprocess.run([
        sys.executable,'-m','pip','install',
        '--only-binary=:all:','--no-compile',
        '--target',py/'packages',
        '-r','requirements.txt'
    ],check=True)

    pg=fetch(
        'https://repo.maven.apache.org/maven2/io/zonky/test/postgres/embedded-postgres-binaries-windows-amd64/16.14.0/embedded-postgres-binaries-windows-amd64-16.14.0.jar',
        'ce225f9a5216efabaf63cb9e0f4e68eac25f2d071113263a48a193ae5f1f5925'
    )

    with zipfile.ZipFile(pg) as z, z.open('postgres-windows-x86_64.txz') as raw:
        with tarfile.open(fileobj=raw,mode='r|xz') as t:
            t.extractall(out/'postgres',filter='data')

    tools=out/'tools'

    clients=fetch(
        'https://get.enterprisedb.com/postgresql/postgresql-16.14-1-windows-x64-binaries.zip',
        '98af1417ba6a8dc30543e560e5407833a3b9e7cc7ed20e73b2006f3aa2f04663'
    )

    extract_clients(clients,tools)

    for exe in ['pg_dump.exe','pg_restore.exe']:
        subprocess.run([tools/exe,'--version'],check=True)

    compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'

    subprocess.run([
        compiler,
        '/nologo',
        '/target:winexe',
        '/reference:System.Windows.Forms.dll',
        '/reference:System.Drawing.dll',
        '/reference:Microsoft.CSharp.dll',
        '/codepage:65001',
        '/win32icon:'+str(root/'windows'/'FracLab.ico'),
        '/platform:x64',
        '/out:'+str(out/'FracLab.exe'),
        str(root / 'windows' / 'Launcher.cs')
    ],check=True)

    subprocess.run([
        py/'python.exe','-B','-c',
        "from app.core.extended_demo import archive,NEW; from pathlib import Path; Path('DEMO.zip').write_bytes(archive(True,NEW))"
    ],cwd=out,check=True)

    subprocess.run([
        out/'FracLab.exe','--smoke'
    ],cwd=out,timeout=420,check=True)

    shutil.make_archive(
        str(root/'dist/FracLab-v0.7.23-Windows-x64'),
        'zip',
        out.parent,
        out.name
    )


if __name__=='__main__':
    package()
