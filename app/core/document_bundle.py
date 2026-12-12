"""ZIP of immutable, currently attached report documents. Never includes other reports or journals."""
import os
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED
from sqlalchemy import select
from . import schema as s
from .db import engine


def read_original(row):
    key=row['storage_key']
    if not key or Path(key).name!=key or '\\' in key:raise ValueError('Недопустимый ключ оригинала.')
    data=(Path(os.environ.get('ORIGINALS_DIR','originals'))/key).read_bytes()
    if sha256(data).hexdigest()!=row['sha256']:raise ValueError('Контрольная сумма оригинала не совпадает.')
    return data


def unique_name(name,used):
    name=Path(str(name or 'document').replace('\\','/')).name.strip()
    if name in ('','.','..'):name='document'
    name=''.join(c if ord(c)>=32 and c not in ':*?"<>|' else '_' for c in name)
    stem,suffix=Path(name).stem,Path(name).suffix
    candidate=name;i=2
    while candidate.casefold() in used:
        candidate=f'{stem} ({i}){suffix}';i+=1
    used.add(candidate.casefold());return candidate


def write_zip(rows, pdf, output):
    used=set()
    with ZipFile(output,'w',ZIP_DEFLATED,allowZip64=True) as z:
        for row in rows:
            z.writestr(unique_name(row['original_name'],used),read_original(row))
        if pdf:
            z.writestr(unique_name(pdf[0],used),pdf[1])
    output.seek(0)


def build(report_id):
    a,j,u,d,r=s.job_assignment,s.import_job,s.document_upload,s.document,s.lab_report
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        report=c.execute(select(r.c.report_number,r.c.document_id).where(r.c.id==report_id)).mappings().one_or_none()
        if report is None:raise FileNotFoundError('Отчёт не найден.')
        rows=c.execute(select(u.c.original_name,d.c.sha256,d.c.storage_key).select_from(a).join(j,j.c.id==a.c.job_id).join(u,u.c.id==j.c.upload_id).join(d,d.c.id==u.c.document_id).where(a.c.report_id==report_id,a.c.confirmed.is_(True),a.c.purpose!='journal').order_by(a.c.job_id)).mappings().all()
        pdf=None
        if report['document_id'] is not None:
            item=c.execute(select(d.c.id,d.c.sha256,d.c.storage_key,d.c.format).where(d.c.id==report['document_id'])).mappings().one()
            if item['format']=='pdf':
                e=s.event
                name=c.execute(select(e.c.details['name'].astext).where(e.c.action=='attach_report_pdf',e.c.entity=='report',e.c.entity_id==report_id,e.c.details['after'].astext==str(item['id'])).order_by(e.c.id.desc()).limit(1)).scalar_one_or_none()
                if not name:name=c.execute(select(u.c.original_name).where(u.c.document_id==item['id']).order_by(u.c.id.desc()).limit(1)).scalar_one_or_none()
                pdf=(name or 'report.pdf',read_original(item))
        if not rows and not pdf:raise FileNotFoundError('Нет прикреплённых документов.')
        output=TemporaryFile(mode='w+b')
        try:write_zip(rows,pdf,output)
        except BaseException:output.close();raise
        return unique_name('Отчёт '+str(report['report_number']).replace('/','-').replace('\\','-')+'.zip',set()),output
