"""Local maintenance, guarded by explicit confirmation. No cascade to CORE."""
from sqlalchemy import select,delete,insert,text,update,func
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


BRANCH_KINDS=('organization','field','well')

def empty_branch_plan(c,kind,id_,lock=False):
    """List the exact hierarchy to be removed, never include reports or other data.
    During execution lock parents top-down against concurrent FK insertions and
    changes to labels/notes; FK constraints remain the final guard.
    """
    from hashlib import sha256
    import json
    if kind not in BRANCH_KINDS:raise ValueError('Этот тип объекта не поддерживает удаление пустой ветки.')
    def read(t,predicate):
        q=select(t).where(predicate).order_by(t.c.id)
        if lock:q=q.with_for_update()
        return [dict(x) for x in c.execute(q).mappings()]
    t=service.TABLES[kind]
    root=read(t,t.c.id==id_)
    if not root:raise ValueError('Объект не найден.')
    groups={k:[] for k in BRANCH_KINDS};groups[kind]=root
    if kind=='organization':groups['field']=read(s.field,s.field.c.organization_id==id_)
    if kind!='well' and groups['field']:
        groups['well']=read(s.well,s.well.c.field_id.in_([r['id'] for r in groups['field']]))
    wells=groups['well'];ids=[r['id'] for r in wells]
    blockers=[]
    if ids:
        for t,label in ((s.lab_report,'Лабораторные отчёты'),(s.frac_operation,'Операции ГРП'),(s.document_upload,'Исходные загрузки'),(s.journal_test,'Записи лабораторных журналов')):
            count=c.execute(select(func.count()).select_from(t).where(t.c.well_id.in_(ids))).scalar_one()
            if count:blockers.append({'label':label,'count':count})
        notes=sum(bool((r.get('description') or '').strip() or (r.get('operations_description') or '').strip() or r.get('description_rows')) for r in wells)
        if notes:blockers.append({'label':'Скважины с описаниями','count':notes})
    objects=[]
    for k in BRANCH_KINDS:
        for row in groups[k]:
            name=row.get('name') if k!='well' else row['number']+(' · куст '+row['pad'] if row['pad'] else '')
            objects.append({'kind':k,'id':row['id'],'name':name,'display_name':row.get('display_name')})
    payload={'objects':objects,'blockers':blockers}
    token=sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return {**payload,'token':token,'allowed':not blockers}


def preview_empty_branch(kind,id_):
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        return empty_branch_plan(c,kind,id_)


def delete_empty_branch(kind,id_,token):
    with engine().begin() as c:
        plan=empty_branch_plan(c,kind,id_,lock=True)
        if not plan['allowed']:raise ValueError('В ветке есть связанные данные. Удаление запрещено.')
        if token!=plan['token']:raise ValueError('Состав ветки изменился. Откройте подтверждение заново.')
        for row in reversed(plan['objects']):
            t=service.TABLES[row['kind']]
            if c.execute(delete(t).where(t.c.id==row['id'])).rowcount!=1:raise ValueError('Состав ветки изменился.')
            service._audit(c,row['kind'],row['id'],'delete_empty_branch',{'root_kind':kind,'root_id':id_,'name':row['name'],'display_name':row['display_name']})
    return {'ok':True,'deleted':len(plan['objects'])}
