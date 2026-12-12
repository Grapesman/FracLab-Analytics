"""Reversible report identity choice, with immutable original document and audit history."""
from datetime import date
from sqlalchemy import select, update, insert, func
from . import schema as s, service
from .db import engine

FIELDS={'ДО':'organization','Месторождение':'field','Скважина':'well','Куст':'pad','Номер отчёта':'report_number','Дата отчёта':'report_date'}


def choices(c,job_ids):
    if not job_ids:return {}
    out={};e=s.event
    for jid,detail in c.execute(select(e.c.entity_id,e.c.details).where(e.c.action=='choose_report_passport',e.c.entity=='import_job',e.c.entity_id.in_(job_ids)).order_by(e.c.id.desc())):
        out.setdefault(jid,detail)
    return out


def current_choice(row,all_choices):
    d=all_choices.get(row['job_id']) or {}
    if d.get('report_id')==row['report_id'] and d.get('revision')==row['updated_at'].isoformat():return d
    return None


def identity(c,rid,lock=False):
    r,w,f,o=s.lab_report,s.well,s.field,s.organization
    q=select(r.c.well_id,r.c.operation_id,r.c.revision_no,r.c.report_number,r.c.report_date,w.c.number.label('well'),w.c.pad,f.c.name.label('field'),o.c.name.label('organization')).select_from(r).join(w,w.c.id==r.c.well_id).join(f,f.c.id==w.c.field_id).join(o,o.c.id==f.c.organization_id).where(r.c.id==rid)
    if lock:q=q.with_for_update(of=r)
    row=c.execute(q).mappings().one_or_none()
    if row is None:raise ValueError('Отчёт не найден.')
    return dict(row)


def snapshot(row):
    return {k:service._json_value(row[k]) for k in FIELDS.values()}


def variants(manual,mismatch):
    excel=dict(manual)
    for label,v in mismatch.items():
        if label not in FIELDS:raise ValueError('Неизвестный параметр паспорта.')
        key=FIELDS[label]
        if str(manual[key]).strip().casefold()!=str(v['target']).strip().casefold():raise ValueError('Параметры отчёта изменились. Проверьте текущую привязку документа.')
        excel[key]=v['source']
    return {'manual':manual,'excel':excel}


def save(report_id,job,source,revision,previous=None):
    from app.imports import review
    if source not in ('manual','excel'):raise ValueError('Выберите источник параметров.')
    a,j,t,r=s.job_assignment,s.import_job,s.candidate,s.lab_report
    with engine().begin() as c:
        # Serialize decisions for this report, preserve report ID and every child link.
        old=identity(c,report_id,lock=True)
        row=c.execute(select(a.c.job_id,a.c.report_id,a.c.updated_at,a.c.purpose,j.c.status).join(j,j.c.id==a.c.job_id).where(a.c.job_id==job,a.c.report_id==report_id,a.c.confirmed.is_(True)).with_for_update(of=a)).mappings().one_or_none()
        if not row or row['purpose']!='report' or row['status']!='validated':raise ValueError('Нужен проверенный паспорт, привязанный к этому отчёту.')
        if revision!=row['updated_at'].isoformat():raise ValueError('Привязка изменилась. Обновите раздел.')
        review._check_integrity(c,job)
        summary=c.execute(select(t.c.value).where(t.c.job_id==job,t.c.target=='summary')).scalar_one()
        if summary.get('errors',0):raise ValueError('В файле есть блокирующие ошибки.')
        mismatch=review.assignment_warnings(c,[job]).get(job,{})
        if not mismatch:raise ValueError('Нет расхождений параметров.')
        existing=current_choice(row,choices(c,[job]))
        if previous!=(existing or {}).get('source'):raise ValueError('Решение уже изменено. Обновите раздел.')
        before=snapshot(old)
        if existing:
            opts=existing['variants']
            if before!=opts[existing['source']]:raise ValueError('Реквизиты отчёта изменены. Проверьте привязку.')
        else:opts=variants(before,mismatch)
        target=opts[source]
        if target!=before:
            # Never silently change other passports or an existing operation's well.
            if c.execute(select(a.c.job_id).where(a.c.report_id==report_id,a.c.confirmed.is_(True),a.c.purpose=='report',a.c.job_id!=job)).first():raise ValueError('Привязано несколько паспортов. Сначала согласуйте их в журнале загрузок.')
            d=date.fromisoformat(target['report_date']) if target['report_date'] else None
            v=service.prepare_hierarchy(**{k:target[k] for k in ('organization','field','well','pad','report_number')},report_date=d)
            if not v['report_number'] or d is None:raise ValueError('Номер и дата отчёта обязательны.')
            parents=service.write_hierarchy(c,{**v,'report_number':None,'report_date':None})
            wid=parents['well']['id']
            if old['operation_id'] is not None and wid!=old['well_id']:raise ValueError('Отчёт связан с операцией другой скважины. Сначала снимите связь с операцией.')
            if c.execute(select(r.c.id).where(r.c.well_id==wid,r.c.report_number==v['report_number'],r.c.report_date==d,r.c.id!=report_id)).first():raise ValueError('Отчёт с такими реквизитами уже существует. Объединение не выполнено.')
            c.execute(update(r).where(r.c.id==report_id).values(well_id=wid,report_number=v['report_number'],report_date=d))
        details={'report_id':report_id,'revision':revision,'source':source,'variants':opts,'before':before,'after':target}
        c.execute(insert(s.event).values(actor='local_user',action='choose_report_passport',entity='import_job',entity_id=job,details=details))
        return {'ok':True,'report_id':report_id,'source':source}
