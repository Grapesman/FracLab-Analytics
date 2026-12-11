#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
echo 'Будут удалены ВСЕ рабочие записи CORE, RAW (метаданные) и STAGING. Файлы оригиналов, аудит и справочник единиц сохранятся. Только тестовая БД grp-local.'
read -r -p 'Введите ОЧИСТИТЬ GRP: ' confirmation
[[ "$confirmation" == 'ОЧИСТИТЬ GRP' ]] || { echo 'Отменено.'; exit 1; }
GRP_BACKUP_KEEP_STOPPED=1 bash scripts/backup.sh
# No CASCADE; a new dependency aborts the transaction instead of deleting unexpected tables.
docker compose exec -T db psql -v ON_ERROR_STOP=1 -U grp_owner -d grp <<'SQL'
BEGIN;
TRUNCATE TABLE staging.job_assignment, staging.issue, staging.candidate, staging.import_job,
 core.recipe_component, core.recipe, core.rheology_fit, core.measurement, core.experiment,
 core.lab_result, core.water_sample, core.journal_test, core.lab_report, core.frac_operation,
 raw.source_reference, raw.document_upload, raw.document, core.well, core.field, core.organization, core.reagent;
INSERT INTO audit.event(actor,action,entity,details) VALUES ('local_user','reset_test_db','database','{"original_files_preserved":true,"audit_preserved":true}');
COMMIT;
SQL
echo 'Рабочие данные очищены. Запустите python3 run.py. Исходные файлы в томе originals сохранены.'
