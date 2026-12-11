#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# != 2 || "$2" != '--confirm' ]]; then echo 'Использование: bash scripts/restore.sh backups/ДАТА --confirm'; exit 2; fi
dir="$1"
(cd "$dir" && shasum -a 256 -c SHA256SUMS)
echo 'Восстановление только в существующую локальную БД той же версии. Приложение будет остановлено.'
docker compose stop app
# No automatic restart on failure: inspect both stores first.
# Only v0.1 supports this script; originals volume is expected empty (import not yet implemented).
docker compose run -T --rm --no-deps --entrypoint sh app -c 'test -z "$(ls -A /data/originals)"' || { echo 'Хранилище оригиналов не пусто. Не перезаписываем автоматически; восстановите из архива вручную.'; exit 1; }
docker compose exec -T db pg_restore -U grp_owner -d grp --clean --if-exists --single-transaction --exit-on-error < "$dir/database.dump"
docker compose run -T --rm --no-deps --entrypoint tar app -C /data/originals -xzf - < "$dir/originals.tar.gz"
docker compose start app
echo 'Восстановление завершено. Проверьте /health и дерево.'
