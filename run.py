"""Local Docker launcher for PyCharm. Standard library only, no application dependencies."""
from pathlib import Path
import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent


def compose(*args):
    subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=True)


def settings():
    path = ROOT / '.env'
    if not path.is_file():
        raise RuntimeError('Нет .env. Для обновления скопируйте .env из старой папки GRP_v0.1. Не создавайте новые пароли для существующей базы. Для чистой установки: bash scripts/setup.sh.')
    values = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, val = line.split('=', 1)
            values[key.strip()] = val.strip().strip('"\'')
    if any(not values.get(k) or values[k] == 'REPLACE_ME' for k in ('OWNER_PASSWORD','APP_PASSWORD','VIEWER_PASSWORD')):
        raise RuntimeError('В .env отсутствуют пароли PostgreSQL или оставлены значения REPLACE_ME.')
    return values


def main():
    parser = argparse.ArgumentParser(description='ГРП: управление локальным Docker-проектом из PyCharm')
    parser.add_argument('action', nargs='?', default='start', choices=['start','stop','status','test','logs','backup','dbeaver','reset-test-db'])
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    try:
        if not shutil.which('docker'):
            raise RuntimeError('Команда docker не найдена. Запустите Docker Desktop; при необходимости проверьте PATH в PyCharm.')
        cfg = settings()
        if args.action == 'dbeaver':
            if sys.platform != 'darwin':raise RuntimeError('Откройте DBeaver вручную; параметры доступны в интерфейсе.')
            subprocess.run(['open','-a','DBeaver'],check=True)
            return 0
        if subprocess.run(['docker','info'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            raise RuntimeError('Docker Engine не запущен или недоступен. Откройте Docker Desktop, дождитесь Engine running и повторите команду.')
        if args.action == 'start':
            # Fixed compose project name grp-local reuses the established data volumes.
            # Orphans include the retired pgAdmin container; volumes are never removed.
            compose('up','--build','-d','--remove-orphans')
            compose('ps','-a')
            port = int(cfg.get('APP_PORT', '8000'))
            base = f'http://127.0.0.1:{port}'
            for _ in range(40):
                try:
                    with urllib.request.urlopen(base+'/health',timeout=2) as response:
                        health=json.load(response)
                    if health.get('status')=='ok' and health.get('version')=='0.7.23':
                        print(f'Программа готова: {base}', flush=True)
                        if not args.no_browser: webbrowser.open(base)
                        return 0
                except (OSError,ValueError): pass
                time.sleep(2)
            raise RuntimeError('Приложение не подтвердило готовность. Проверьте: python3 run.py logs')
        if args.action == 'stop': compose('stop')
        elif args.action == 'status': compose('ps','-a')
        elif args.action == 'test': compose('exec','-T','-e','GRP_TEST_POSTGRES=1','app','python','-m','pytest','-q','-p','no:cacheprovider')
        elif args.action == 'logs': compose('logs','--tail=100','app','db','migrate')
        elif args.action == 'backup': subprocess.run(['bash','scripts/backup.sh'],cwd=ROOT,check=True)
        elif args.action == 'reset-test-db': subprocess.run(['bash','scripts/reset_test_db.sh'],cwd=ROOT,check=True)
        return 0
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f'Ошибка запуска: {exc}',file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
