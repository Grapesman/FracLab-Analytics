"""Maintenance for the local GRP database. Explicit allowlist, no CASCADE.
UI reset requires explicit confirmation and matching counts. No automatic backup.
"""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import os, re, subprocess, uuid
from sqlalchemy import select, func, text, insert
from . import schema as s, service
from .db import engine, database_url
from .original_cleanup import result_with_cleanup

# Explicitly preserve audit and the unit dictionary. Never reset sequences (audit IDs remain meaningful).
RESET_TABLES = (s.operation_dataset,s.stage_file,s.frac_stage,s.water_registry_file, s.job_assignment, s.issue, s.candidate, s.import_job,
    s.recipe_component, s.recipe, s.rheology_fit, s.measurement, s.experiment,
    s.lab_result, s.water_sample, s.journal_test, s.lab_report, s.frac_operation,
    s.source_reference, s.document_upload, s.document, s.well, s.field, s.organization, s.reagent)
PRESERVED_TABLES = (s.unit, s.event, s.change)
TABLE_NAMES = ', '.join(t.fullname for t in RESET_TABLES)
KINDS = {'upload':s.import_job,'water_registry_file':s.water_registry_file,'stage_file':s.stage_file, **service.TABLES}
LABELS={'water_registry_file':'original_name','stage_file':'original_name','organization':'name','field':'name','well':'number','operation':'operation_key','report':'report_number'}


def counts_on(conn):
    return {t.fullname:conn.execute(select(func.count()).select_from(t)).scalar_one() for t in RESET_TABLES}


def overview():
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        return {'counts':counts_on(c),'preserved':{t.fullname:c.execute(select(func.count()).select_from(t)).scalar_one() for t in PRESERVED_TABLES}}


def inventory(kind,offset,limit):
    if kind not in KINDS:raise ValueError('Неизвестный тип записи.')
    t=KINDS[kind]
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        total=c.execute(select(func.count()).select_from(t)).scalar_one()
        if kind=='upload':
            u,a,r,w,f,o=s.document_upload,s.job_assignment,s.lab_report,s.well,s.field,s.organization
            q=select(t.c.id,u.c.original_name.label('name'),t.c.status,t.c.template,a.c.purpose,r.c.report_number,w.c.number.label('well'),f.c.name.label('field'),o.c.name.label('organization')).select_from(t).join(u,u.c.id==t.c.upload_id).outerjoin(a,a.c.job_id==t.c.id).outerjoin(r,r.c.id==a.c.report_id).outerjoin(w,w.c.id==r.c.well_id).outerjoin(f,f.c.id==w.c.field_id).outerjoin(o,o.c.id==f.c.organization_id)
        elif kind in ('water_registry_file','stage_file'):
            q=select(t.c.id,t.c.original_name.label('name'))
        else:
            q=select(t.c.id,t.c[LABELS[kind]].label('name')).select_from(t)
            if kind=='report':q=q.add_columns(t.c.report_date,t.c.operation_id)
            if kind=='operation':q=q.add_columns(t.c.operation_date)
            if kind=='well':q=q.add_columns(t.c.pad)
            w,f,o=s.well,s.field,s.organization
            if kind in ('report','operation'):q=q.join(w,w.c.id==t.c.well_id).add_columns(w.c.number.label('well'))
            if kind in ('report','operation','well'):q=q.join(f,f.c.id==w.c.field_id).add_columns(f.c.name.label('field'))
            if kind!='organization':q=q.join(o,o.c.id==f.c.organization_id).add_columns(o.c.name.label('organization'))
        rows=[dict(x) for x in c.execute(q.order_by(t.c.id.desc()).offset(offset).limit(limit)).mappings()]
        return {'total':total,'rows':rows}


def backup_dir():
    return Path(os.environ.get('ORIGINALS_DIR','originals')) / '.maintenance-backups'


def backup_file(token):
    if not re.fullmatch(r'[0-9a-f]{32}',token):raise ValueError('Неверный идентификатор копии.')
    path=backup_dir()/(token+'.dump')
    if not path.is_file():raise ValueError('Резервная копия не найдена.')
    return path


def make_backup():
    """Use read-only pg_dump connection; caller holds locks preventing operational writes.
    The dump contains all application schemas (including preserved data), not the originals volume.
    """
    url=database_url();root=backup_dir();root.mkdir(mode=0o700,parents=True,exist_ok=True)
    token=uuid.uuid4().hex;path=root/(token+'.dump');partial=root/(token+'.partial')
    env={**os.environ,'PGPASSWORD':url.password or '', 'PGCONNECT_TIMEOUT':'5'}
    cmd=['pg_dump','--format=custom','--no-owner','--no-acl','--host',url.host,'--port',str(url.port),'--username',url.username,'--dbname',url.database,'--lock-wait-timeout=10000']
    for schema in ('raw','staging','core','audit','analytics'):cmd.extend(['--schema',schema])
    try:
        # No shell, no database password in command arguments or response.
        with partial.open('xb') as f:
            os.chmod(partial,0o600)
            subprocess.run(cmd,stdout=f,stderr=subprocess.PIPE,env=env,check=True,timeout=180)
            f.flush();os.fsync(f.fileno())
        if partial.stat().st_size==0:raise ValueError('Пустая резервная копия.')
        subprocess.run(['pg_restore','--list',str(partial)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=60)
        # Stream digest rather than loading large production-sized files into memory.
        digest=sha256()
        with partial.open('rb') as f:
            for chunk in iter(lambda:f.read(1024*1024),b''):digest.update(chunk)
        partial.replace(path)
        return {'token':token,'size':path.stat().st_size,'sha256':digest.hexdigest(),'created_at':datetime.now(timezone.utc).isoformat()}
    except (OSError,subprocess.SubprocessError,ValueError) as e:
        raise ValueError('Не удалось создать или проверить резервную копию. Очистка отменена. Проверьте свободное место и доступность PostgreSQL.') from e
    finally:partial.unlink(missing_ok=True)


def reset(expected_counts):
    # Only the existing local database and the configured non-owner app role.
    url=database_url()
    if url.database!='grp' or url.username!='grp_app' or url.host not in ('db','127.0.0.1','localhost'):
        raise ValueError('Очистка разрешена только для локальной БД grp.')
    with engine().begin() as c:
        c.execute(text("SET LOCAL lock_timeout = '10s'"))
        # Lock the working tables before checking the counts and truncating.
        c.execute(text('LOCK TABLE '+TABLE_NAMES+' IN ACCESS EXCLUSIVE MODE'))
        before=counts_on(c)
        if before!=expected_counts:raise ValueError('Данные изменились после предпросмотра. Обновите список и подтвердите очистку заново.')
        c.execute(text('TRUNCATE TABLE '+TABLE_NAMES))
        after=counts_on(c)
        if any(after.values()):raise ValueError('Контроль количества записей не пройден. Очистка отменена.')
        c.execute(insert(s.event).values(actor='local_user',action='reset_test_db_ui',entity='database',details={'before':before,'automatic_backup':False,'original_cleanup_requested':True,'audit_preserved':True}))
    return result_with_cleanup({'ok':True,'before':before,'after':after},all_managed=True,get_engine=engine)
