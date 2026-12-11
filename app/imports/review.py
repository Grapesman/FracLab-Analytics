"""Confirmed routing only. The preview never treats unvalidated data as CORE."""
from sqlalchemy import select,insert,func
import re
from datetime import date
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.core.db import engine
from app.core import schema as s
from .purpose import PURPOSES,suggest,compatible

SPECIAL={'sst':'sst','stability':'stability','recipe':'stability','recipe_1_0':'stability','recipe_2_2':'stability','combined':'stability','rcp':'rcp','hydration':'hydration'}
TARGETS={'water':['water'],'recipes':['recipe'],'chem':['recipe'],'experiments':['grace_detail','grace_fit','brookfield','normalized_measurement','hydration_curve','temperature_curve'],'sst':['grace_detail','grace_fit','brookfield','normalized_measurement'],'stability':['grace_detail','grace_fit','brookfield','normalized_measurement'],'rcp':['grace_detail','grace_fit','brookfield','normalized_measurement'],'hydration':['grace_detail','grace_fit','brookfield','normalized_measurement','hydration_curve'],'temperature':['temperature_curve']}
def info(conn,job):
    j,u,a=s.import_job,s.document_upload,s.job_assignment
    row=conn.execute(select(j.c.id,j.c.template,j.c.status,u.c.original_name,a.c.report_id,a.c.purpose,a.c.confirmed).join(u,u.c.id==j.c.upload_id).outerjoin(a,a.c.job_id==j.c.id).where(j.c.id==job)).mappings().one_or_none()
    if not row:raise ValueError('Загрузка не найдена.')
    result=dict(row);result['suggested']=suggest(row['original_name'],row['template'])
    if row['template'] in ('report_modern','report_legacy'):
        t=s.candidate
        passport={}
        for p in conn.execute(select(t.c.value).where(t.c.job_id==job,t.c.target=='report_passport')).scalars():passport.update(p.get('values',{}))
        location=passport.get('location');result['passport_location']=location
        if passport.get('field') and passport.get('well'):
            result['standard_passport']={k:passport.get(k) for k in ('client','field','well','pad','report_number','test_date')}
        if isinstance(location,str):
            match=re.search(r'^(.*?),\s*скв\.?\s*([^,;]+)',location,re.I)
            if match:
                field,well=map(str.strip,match.groups());result['passport_well']=well;result['passport_field']=field
                rr,ww,ff=s.lab_report,s.well,s.field
                q=select(rr.c.id).join(ww,ww.c.id==rr.c.well_id).join(ff,ff.c.id==ww.c.field_id).where(ww.c.number==well,func.lower(ff.c.name)==field.lower())
                if passport.get('test_date'):q=q.where(rr.c.report_date==date.fromisoformat(passport['test_date']))
                if passport.get('report_number'):q=q.where(rr.c.report_number==passport['report_number'])
                matches=conn.execute(q).scalars().all()
                if len(matches)==1:result['suggested_report_id']=matches[0]
    return result

def assignment(job):
    with engine().connect() as c:return info(c,job)

def assign(job,report_id,purpose,confirmed):
    if purpose not in PURPOSES:raise ValueError('Неизвестное назначение.')
    with engine().begin() as c:
        before=info(c,job)
        if confirmed and (purpose=='auto' or not compatible(purpose,before['template'])):raise ValueError('Назначение не соответствует распознанной структуре. Сначала уточните его.')
        if report_id is not None:
            if purpose=='journal' or before['template']=='journal':raise ValueError('Журнал относится ко многим объектам; не привязывайте его к одному отчёту.')
            if not confirmed:raise ValueError('Подтвердите назначение и принадлежность отчёту.')
            rr,ww,ff=s.lab_report,s.well,s.field
            selected=c.execute(select(ww.c.number,ff.c.name,rr.c.report_number,rr.c.report_date,ww.c.pad,s.organization.c.name.label('organization')).select_from(rr).join(ww,ww.c.id==rr.c.well_id).join(ff,ff.c.id==ww.c.field_id).join(s.organization,s.organization.c.id==ff.c.organization_id).where(rr.c.id==report_id)).one_or_none()
            if not selected:raise ValueError('Отчёт не найден.')
            if before.get('passport_well') and (before['passport_well']!=selected.number or before['passport_field'].casefold()!=selected.name.casefold()):raise ValueError('Скважина или месторождение не соответствует паспорту документа.')
            passport=before.get('standard_passport')
            if passport and any((passport.get(k) is not None and str(passport[k]).strip().casefold()!=str(v).strip().casefold()) for k,v in [('client',selected.organization),('field',selected.name),('well',selected.number),('pad',selected.pad),('report_number',selected.report_number),('test_date',selected.report_date)]):raise ValueError('Паспорт стандартного отчёта не совпадает с реквизитами выбранного отчёта. Уточните общество, месторождение, скважину, куст, номер и дату.')
            # Serialize assignments by document. Never show two processing revisions for one report.
            from sqlalchemy import text
            doc=c.execute(select(s.document_upload.c.document_id).join(s.import_job,s.import_job.c.upload_id==s.document_upload.c.id).where(s.import_job.c.id==job)).scalar_one()
            c.execute(text('SELECT pg_advisory_xact_lock(:key)'),{'key':doc})
            a,j,u=s.job_assignment,s.import_job,s.document_upload
            if c.execute(select(a.c.job_id).join(j,j.c.id==a.c.job_id).join(u,u.c.id==j.c.upload_id).where(a.c.report_id==report_id,a.c.confirmed.is_(True),u.c.document_id==doc,a.c.job_id!=job)).first():raise ValueError('Другая обработка этого оригинала уже привязана к отчёту. Сначала снимите прежнюю привязку.')
        q=pg_insert(s.job_assignment).values(job_id=job,report_id=report_id,purpose=purpose,confirmed=confirmed)
        c.execute(q.on_conflict_do_update(index_elements=['job_id'],set_=dict(report_id=report_id,purpose=purpose,confirmed=confirmed,updated_at=func.now())))
        c.execute(insert(s.event).values(actor='local_user',action='assign_staging',entity='import_job',entity_id=job,details={'before':{k:before[k] for k in ('report_id','purpose','confirmed')},'after':{'report_id':report_id,'purpose':purpose,'confirmed':confirmed}}))
        return info(c,job)

def groups(job):
    with engine().connect() as c:
        info(c,job)
        q=select(s.issue.c.severity,s.issue.c.code,func.count().label('count')).where(s.issue.c.job_id==job).group_by(s.issue.c.severity,s.issue.c.code).order_by(func.count().desc())
        return [dict(x) for x in c.execute(q).mappings()]

def preview(report_id,category,offset=0,limit=50,job_id=None):
    a,j,u,t=s.job_assignment,s.import_job,s.document_upload,s.candidate
    with engine().connect() as c:
        pred=(a.c.report_id==report_id)&a.c.confirmed.is_(True)
        docs=[dict(r) for r in c.execute(select(a.c.job_id,a.c.purpose,j.c.status,u.c.original_name).join(j,j.c.id==a.c.job_id).join(u,u.c.id==j.c.upload_id).where(pred).order_by(a.c.job_id)).mappings()]
        if category=='documents':return {'documents':docs,'rows':[],'total':len(docs)}
        if category not in TARGETS:return {'documents':[],'rows':[],'total':0}
        if category in ('hydration','temperature'):docs=[d for d in docs if d['purpose'] in (category,'report','lab_series')]
        elif category in SPECIAL.values():docs=[d for d in docs if SPECIAL.get(d['purpose'])==category]
        elif category in ('water','recipes','chem'):docs=[d for d in docs if d['purpose']=='report']
        else:docs=[d for d in docs if d['purpose']!='journal']
        # Never silently hide old integrity failures: skip affected candidate rows and report why.
        valid=[]
        for d in docs:
            job=d['job_id'];p=t.c.job_id==job
            expected=c.execute(select(t.c.value).where(p,t.c.target=='summary')).scalars().first()
            actual=c.execute(select(func.count()).select_from(t).where(p,t.c.target.not_in(['summary','raw_sheet_row','validation_issue']))).scalar_one()
            d['integrity_ok']=bool(expected and expected.get('candidates')==actual)
            d['section_rows']=c.execute(select(func.count()).select_from(t).where(p,t.c.target.in_(TARGETS[category]))).scalar_one()
            if d['integrity_ok'] and (job_id is None or job_id==job):valid.append(job)
        p=t.c.job_id.in_(valid)&t.c.target.in_(TARGETS[category]);total=c.execute(select(func.count()).select_from(t).where(p)).scalar_one()
        rows=[{**r.value,'job_id':r.job_id} for r in c.execute(select(t.c.value,t.c.job_id).where(p).order_by(t.c.job_id,t.c.id).offset(offset).limit(limit))]
        return {'documents':docs,'rows':rows,'total':total}
