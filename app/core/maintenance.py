"""Local maintenance, guarded by explicit confirmation. No cascade to CORE."""
from sqlalchemy import select,delete,insert,text,update
from . import schema as s,service
from .db import engine

def delete_job(job_id):
    with engine().begin() as c:
        # Lock job against concurrent assignments (FK check), and retain immutable RAW uploads.
        j=c.execute(select(s.import_job.c.status).where(s.import_job.c.id==job_id).with_for_update()).scalar_one_or_none()
        if j is None:raise ValueError('Загрузка не найдена.')
        if j=='published':raise ValueError('Опубликованную загрузку удалять нельзя.')
        for t in (s.job_assignment,s.issue,s.candidate):c.execute(delete(t).where(t.c.job_id==job_id))
        c.execute(delete(s.import_job).where(s.import_job.c.id==job_id))
        c.execute(insert(s.event).values(actor='local_user',action='delete_staging_job',entity='import_job',entity_id=job_id,details={'status':j,'raw_preserved':True}))
    return {'ok':True}

def delete_empty(kind,id):
    if kind not in service.TABLES:raise ValueError('Неизвестный тип объекта.')
    t=service.TABLES[kind]
    with engine().begin() as c:
        # FK restrictions block any object with dependents. No automatic cascade.
        result=c.execute(delete(t).where(t.c.id==id))
        if result.rowcount!=1:raise ValueError('Объект не найден.')
        c.execute(insert(s.event).values(actor='local_user',action='delete_empty_object',entity=kind,entity_id=id))
    return {'ok':True}


def delete_report(report_id):
    """Remove a report and detach unpublished staging, retaining originals and audit.
    Any dependent CORE data blocks deletion and rolls back detachments."""
    with engine().begin() as c:
        if c.execute(select(s.lab_report.c.id).where(s.lab_report.c.id==report_id).with_for_update()).first() is None:
            raise ValueError('Отчёт не найден.')
        a,j=s.job_assignment,s.import_job
        links=c.execute(select(a.c.job_id,j.c.status).join(j,j.c.id==a.c.job_id).where(a.c.report_id==report_id).order_by(a.c.job_id).with_for_update(of=a)).all()
        if any(r.status=='published' for r in links):raise ValueError('Отчёт содержит опубликованные загрузки; удаление запрещено.')
        c.execute(update(a).where(a.c.report_id==report_id).values(report_id=None,confirmed=False))
        c.execute(delete(s.lab_report).where(s.lab_report.c.id==report_id))
        c.execute(insert(s.event).values(actor='local_user',action='delete_report',entity='report',entity_id=report_id,details={'detached_jobs':[r.job_id for r in links],'raw_preserved':True}))
    return {'ok':True,'detached':len(links)}
