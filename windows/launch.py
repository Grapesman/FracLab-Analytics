"""Portable Windows test edition. All mutable state belongs to the current user."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser

import psycopg
from psycopg import sql
from alembic import command
from alembic.config import Config
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
PG = ROOT / 'postgres' / 'bin'
HOST = '127.0.0.1'


def port():
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def prepare(home, db, keys):
    if (db / 'PG_VERSION').exists():
        return
    pw = home / 'init-password'
    try:
        pw.write_text(keys['grp_owner']+'\n', encoding='ascii')
        subprocess.run([PG/'initdb.exe','-D',db,'-U','grp_owner','--locale=C','-E','UTF8',
                        '--auth=scram-sha-256','--pwfile',pw], check=True)
    finally:
        pw.unlink(missing_ok=True)


def migrate(keys, dbport):
    def connect(name):
        return psycopg.connect(host=HOST, port=dbport, user='grp_owner', dbname=name,
                               password=keys['grp_owner'], autocommit=True, connect_timeout=5)
    with connect('postgres') as c:
        for role in ('grp_app','grp_viewer'):
            if not c.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(role,)).fetchone():
                c.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {}').format(
                    sql.Identifier(role), sql.Literal(keys[role])))
        if not c.execute("SELECT 1 FROM pg_database WHERE datname='grp'").fetchone():
            c.execute('CREATE DATABASE grp')
    with connect('grp') as c:
        c.execute('REVOKE CREATE ON SCHEMA public FROM PUBLIC')
        c.execute('REVOKE ALL ON DATABASE grp FROM PUBLIC')
        c.execute('GRANT CONNECT ON DATABASE grp TO grp_app, grp_viewer')
    os.environ.update(DB_NAME='grp', DB_HOST=HOST, DB_PORT=str(dbport), HOST_DB_PORT=str(dbport),
                      DB_USER='grp_owner', DB_PASSWORD=keys['grp_owner'])
    command.upgrade(Config('alembic.ini'),'head')
    os.environ.update(DB_USER='grp_app',DB_PASSWORD=keys['grp_app'])


def serve(smoke):
    from app.main import app
    http_port = port()
    url = f'http://{HOST}:{http_port}'
    server = uvicorn.Server(uvicorn.Config(app,host=HOST,port=http_port,access_log=False))
    result = []
    def ready():
        try:
            for _ in range(150):
                if server.started:
                    break
                time.sleep(.1)
            client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with client.open(url+'/health',timeout=10) as response:
                if json.load(response)['version'] != '0.7.23':
                    raise RuntimeError('Unexpected version')
            if smoke:
                for path in ['/','/api/tree','/static/table_plot.js','/api/template-library/file/report']:
                    with client.open(url+path,timeout=20) as r:
                        assert r.read()
            else:
                print(url, ' — для остановки нажмите Ctrl+C в этом окне.')
                webbrowser.open(url)
            result.append(True)
        finally:
            if smoke or not result:
                server.should_exit = True
    thread = threading.Thread(target=ready,daemon=True)
    thread.start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    if not result:
        raise RuntimeError('Local health check failed')


def run(home,smoke):
    import msvcrt
    home.mkdir(parents=True,exist_ok=True)
    with (home/'instance.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        db = home/'database'
        credentials = home/'local.json'
        if not credentials.exists() and not db.exists():
            with credentials.open('x') as out:
                json.dump({role:secrets.token_urlsafe(32) for role in ('grp_owner','grp_app','grp_viewer')},out)
        keys = json.loads(credentials.read_text())
        os.environ['ORIGINALS_DIR'] = str(home/'originals')
        os.environ['PATH'] = str(ROOT/'tools')+os.pathsep+os.environ['PATH']
        prepare(home,db,keys)
        ctl = [PG/'pg_ctl.exe','-D',db]
        if subprocess.run(ctl+['status'],stdout=subprocess.DEVNULL).returncode == 0:
            raise RuntimeError('PostgreSQL is already running for this profile. Restart Windows and retry.')
        dbport = port()
        subprocess.run(ctl+['-w','-l',home/'postgres.log','-o',f'-h {HOST} -p {dbport}','start'],check=True)
        try:
            migrate(keys,dbport)
            if smoke:
                from app.core import bundle_import
                from fastapi import UploadFile
                with (ROOT/'DEMO.zip').open('rb') as f:
                    loaded = bundle_import.load_bundle([UploadFile(filename='DEMO.zip',file=f)])
                    assert loaded['ok'], loaded
                with (ROOT/'DEMO.zip').open('rb') as f:
                    check = bundle_import.check_bundle([UploadFile(filename='DEMO.zip',file=f)])
                    assert check['existing'] and check['total']==64
            serve(smoke)
        finally:
            subprocess.run(ctl+['-w','-m','fast','stop'],check=True)


if __name__=='__main__':
    os.chdir(ROOT)
    if '--smoke' in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            system32 = Path(os.environ['SystemRoot']) / 'System32'
            account = subprocess.check_output([
                system32 / 'whoami.exe', '/user', '/fo', 'csv', '/nh'
            ], encoding='ascii', errors='replace')
            sid = account.strip().rsplit(',', 1)[-1].strip('" ')
            subprocess.run([
                system32 / 'icacls.exe', tmp,
                '/grant', f'*{sid}:(OI)(CI)F'
            ], check=True)
            run(Path(tmp), True)
    else:
        run(Path(os.environ['LOCALAPPDATA'])/'FracLabAnalytics'/'Test-0723', False)
