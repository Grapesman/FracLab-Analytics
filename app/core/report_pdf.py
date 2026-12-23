"""Original PDF attachments, linked to a single laboratory report ID, never parsed as Excel."""
from hashlib import sha256
from pathlib import Path
import os, re
from sqlalchemy import select, insert, update, Text, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from . import schema as s
from .db import engine
from app.imports.store import save_original
from .original_cleanup import purge_documents, result_with_cleanup

MAX_BYTES = 50 * 1024 * 1024

def check_pdf(payload, name):
    name=Path((name or '').replace('\\','/')).name[:500]
    if not name.lower().endswith('.pdf') or not re.match(rb'%PDF-[12]\.\d',payload) or b'%%EOF' not in payload[-4096:]:
        raise ValueError('Выберите исходный PDF с корректным заголовком и концом файла.')
    if len(payload)>MAX_BYTES:raise ValueError('PDF превышает 50 МиБ.')
    return name

def attach(report_id, payload, name, replace=False):
    name=check_pdf(payload,name);digest=sha256(payload).hexdigest()
    with engine().begin() as c:
        report=c.execute(select(s.lab_report.c.id,s.lab_report.c.document_id).where(s.lab_report.c.id==report_id).with_for_update()).one_or_none()
        if report is None:raise ValueError('Лабораторный отчёт не найден.')
        if report.document_id is not None:
            old=c.execute(select(s.document.c.format,s.document.c.sha256).where(s.document.c.id==report.document_id)).one()
            if old.format!='pdf':raise ValueError('У отчёта уже есть связь с документом другого формата. Не заменяем её автоматически.')
            if old.sha256==digest:return {'ok':True,'unchanged':True}
            if not replace:raise ValueError('PDF уже прикреплён. Подтвердите замену.')
        key=digest+'.pdf'
        doc=c.execute(pg_insert(s.document).values(sha256=digest,byte_size=len(payload),format='pdf',storage_key=key).on_conflict_do_nothing(index_elements=['sha256']).returning(s.document.c.id)).scalar_one_or_none()
        if doc is None:doc=c.execute(select(s.document.c.id).where(s.document.c.sha256==digest,s.document.c.format=='pdf').with_for_update()).scalar_one()
        save_original(payload,digest,'pdf')
        c.execute(insert(s.document_upload).values(document_id=doc,original_name=name))
        c.execute(update(s.lab_report).where(s.lab_report.c.id==report_id).values(document_id=doc))
        c.execute(insert(s.event).values(actor='local_user',action='attach_report_pdf',entity='report',entity_id=report_id,details={'before':report.document_id,'after':doc,'sha256':digest,'name':name}))
        keys=purge_documents(c,[report.document_id])
    return result_with_cleanup({'ok':True},keys,get_engine=engine)

def metadata(report_id):
    d,r,u=s.document,s.lab_report,s.document_upload
    # Preserve the report-specific name even if identical bytes are used in another report.
    audit_name=select(s.event.c.details['name'].astext).where(s.event.c.entity=='report',s.event.c.entity_id==report_id,s.event.c.action=='attach_report_pdf',s.event.c.details['after'].astext==d.c.id.cast(Text)).order_by(s.event.c.id.desc()).limit(1).correlate(d).scalar_subquery()
    fallback=select(u.c.original_name).where(u.c.document_id==d.c.id).order_by(u.c.id.desc()).limit(1).correlate(d).scalar_subquery()
    name=func.coalesce(audit_name,fallback)
    with engine().connect() as c:
        row=c.execute(select(d.c.id,d.c.byte_size,d.c.sha256,d.c.storage_key,name.label('name')).select_from(r).join(d,d.c.id==r.c.document_id).where(r.c.id==report_id,d.c.format=='pdf')).mappings().one_or_none()
    return dict(row) if row else None

def read(report_id):
    row=metadata(report_id)
    if row is None:raise FileNotFoundError('PDF не прикреплён.')
    key=row['storage_key']
    if key!=row['sha256']+'.pdf' or Path(key).name!=key:raise ValueError('Некорректный ключ оригинала.')
    payload=(Path(os.environ.get('ORIGINALS_DIR','originals'))/key).read_bytes()
    if sha256(payload).hexdigest()!=row['sha256']:raise ValueError('Контрольная сумма PDF не совпадает.')
    return row['name'] or 'report.pdf',payload

def detach(report_id,expected_document_id=None):
    with engine().begin() as c:
        r=c.execute(select(s.lab_report.c.document_id).where(s.lab_report.c.id==report_id).with_for_update()).one_or_none()
        if r is None:raise ValueError('Отчёт не найден.')
        if expected_document_id is not None and r.document_id!=expected_document_id:raise ValueError('PDF изменился. Обновите страницу перед удалением.')
        if r.document_id is None:return {'ok':True}
        fmt=c.execute(select(s.document.c.format).where(s.document.c.id==r.document_id)).scalar_one()
        if fmt!='pdf':raise ValueError('Связь с документом другого формата не изменена.')
        c.execute(update(s.lab_report).where(s.lab_report.c.id==report_id).values(document_id=None))
        keys=purge_documents(c,[r.document_id])
        c.execute(insert(s.event).values(actor='local_user',action='detach_report_pdf',entity='report',entity_id=report_id,details={'before':r.document_id,'removed_original_keys':keys}))
    return result_with_cleanup({'ok':True},keys,get_engine=engine)
