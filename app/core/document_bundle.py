"""ZIP of immutable, currently attached originals, scoped to a report or well."""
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


def _build_well_documents(well_id, *, input_control):
    """All attached laboratory packages of one well; input control also includes water and material originals."""
    a,j,u,d,r=s.job_assignment,s.import_job,s.document_upload,s.document,s.lab_report
    water,stage,operation=s.water_registry_file,s.stage_file,s.frac_operation
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        well=c.execute(select(s.well.c.number).where(s.well.c.id==well_id)).scalar_one_or_none()
        if well is None:raise FileNotFoundError('Скважина не найдена.')
        cols=(d.c.sha256,d.c.storage_key)
        rows=list(c.execute(select(u.c.original_name,*cols).select_from(a).join(j,j.c.id==a.c.job_id)
            .join(u,u.c.id==j.c.upload_id).join(d,d.c.id==u.c.document_id).join(r,r.c.id==a.c.report_id)
            .where(r.c.well_id==well_id,a.c.confirmed.is_(True),a.c.purpose!='journal').order_by(a.c.job_id)).mappings())
        from sqlalchemy import func, Text
        e=s.event
        audit_name=select(e.c.details['name'].astext).where(e.c.entity=='report',e.c.entity_id==r.c.id,
            e.c.action=='attach_report_pdf',e.c.details['after'].astext==d.c.id.cast(Text)).order_by(e.c.id.desc()).limit(1).correlate(r,d).scalar_subquery()
        fallback=select(u.c.original_name).where(u.c.document_id==d.c.id).order_by(u.c.id.desc()).limit(1).correlate(d).scalar_subquery()
        rows+=list(c.execute(select(func.coalesce(audit_name,fallback,'report.pdf').label('original_name'),*cols)
            .select_from(r).join(d,d.c.id==r.c.document_id).where(r.c.well_id==well_id,d.c.format=='pdf').order_by(r.c.id)).mappings())
        if input_control:
            rows+=list(c.execute(select(water.c.original_name,*cols).select_from(water).join(d,d.c.id==water.c.document_id)
                .where(water.c.well_id==well_id).order_by(water.c.id)).mappings())
            rows+=list(c.execute(select(stage.c.original_name,*cols).select_from(stage).join(d,d.c.id==stage.c.document_id)
                .join(operation,operation.c.id==stage.c.operation_id).where(operation.c.well_id==well_id,stage.c.section=='water').order_by(stage.c.id)).mappings())
        if not rows:raise FileNotFoundError('Нет прикреплённых документов.')
        output=TemporaryFile(mode='w+b')
        try:write_zip(rows,None,output)
        except BaseException:output.close();raise
        return unique_name(('Входной контроль - ' if input_control else 'Лабораторные исследования - ')+well.replace('/','-').replace('\\','-')+'.zip',set()),output


def build_input_control(well_id):
    return _build_well_documents(well_id,input_control=True)


def build_lab_documents(well_id):
    return _build_well_documents(well_id,input_control=False)


def build_selection(items):
    """Archive exactly the attached originals in the visible parent table."""
    a,j,u,d,r=s.job_assignment,s.import_job,s.document_upload,s.document,s.lab_report
    water,stage=s.water_registry_file,s.stage_file
    cols=(d.c.sha256,d.c.storage_key)
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        rows=[]
        from sqlalchemy import func, Text
        e=s.event
        audit_name=select(e.c.details['name'].astext).where(e.c.entity=='report',e.c.entity_id==r.c.id,
            e.c.action=='attach_report_pdf',e.c.details['after'].astext==d.c.id.cast(Text)).order_by(e.c.id.desc()).limit(1).correlate(r,d).scalar_subquery()
        fallback=select(u.c.original_name).where(u.c.document_id==d.c.id).order_by(u.c.id.desc()).limit(1).correlate(d).scalar_subquery()
        seen=set()
        for item in items:
            kind,key=item.kind,item.id
            if (kind,key) in seen:continue
            seen.add((kind,key))
            if kind=='upload':
                q=select(u.c.original_name,*cols).select_from(a).join(j,j.c.id==a.c.job_id).join(u,u.c.id==j.c.upload_id).join(d,d.c.id==u.c.document_id).where(a.c.job_id==key,a.c.confirmed.is_(True),a.c.report_id.is_not(None),a.c.purpose!='journal')
            elif kind in ('stage_file','water_registry_file'):
                t=stage if kind=='stage_file' else water
                q=select(t.c.original_name,*cols).select_from(t).join(d,d.c.id==t.c.document_id).where(t.c.id==key)
            elif kind=='pdf':
                q=select(func.coalesce(audit_name,fallback,'report.pdf').label('original_name'),*cols).select_from(r).join(d,d.c.id==r.c.document_id).where(r.c.id==key,d.c.id==item.document_id,d.c.format=='pdf')
            else:raise ValueError('Неизвестный тип документа.')
            row=c.execute(q).mappings().one_or_none()
            if row is None:raise ValueError('Список документов изменился. Обновите раздел.')
            rows.append(row)
        if not rows:raise ValueError('Нет прикреплённых документов.')
        output=TemporaryFile(mode='w+b')
        try:write_zip(rows,None,output)
        except BaseException:output.close();raise
        return 'Загруженные документы.zip',output
