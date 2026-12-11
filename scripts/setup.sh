#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -f .env ]]; then echo 'Файл .env уже существует; пароли сохранены.'; exit 0; fi
command -v openssl >/dev/null
umask 077
{
  for key in OWNER_PASSWORD APP_PASSWORD VIEWER_PASSWORD; do
    printf '%s=%s\n' "$key" "$(openssl rand -hex 24)"
  done
  printf 'APP_PORT=8000\nDB_PORT=5433\n'
} > .env
echo 'Создан .env с уникальными паролями. Не публикуйте его.'
