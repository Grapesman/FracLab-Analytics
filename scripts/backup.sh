#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p backups
stamp=$(date +%Y%m%d-%H%M%S)
dir="backups/$stamp"
mkdir "$dir"
# Stop writers; do not make manual SQL changes during backup.
docker compose up -d --wait db
docker compose stop app
if [[ "${GRP_BACKUP_KEEP_STOPPED:-0}" != 1 ]]; then
  trap 'docker compose start app >/dev/null || true' EXIT
fi
docker compose exec -T db pg_dump -U grp_owner -d grp -Fc > "$dir/database.dump"
docker compose run -T --rm --no-deps --entrypoint tar app -C /data/originals -czf - . > "$dir/originals.tar.gz"
# Verify readability and checksums before declaring success.
docker compose exec -T db pg_restore -l < "$dir/database.dump" > /dev/null
tar -tzf "$dir/originals.tar.gz" > /dev/null
(cd "$dir" && shasum -a 256 database.dump originals.tar.gz > SHA256SUMS && shasum -a 256 -c SHA256SUMS)
echo "Резервная копия: $dir"
