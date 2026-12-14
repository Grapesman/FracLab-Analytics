"""Staging-only import. All raw rows and candidates stored in one DB transaction per workbook."""
from hashlib import sha256
from pathlib import Path
import os, tempfile, logging
from sqlalchemy import select,insert,update,func,or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.core.db import engine
from app.core import schema as s
from .reader import detect_format, address
from .validate import analyze

log=logging.getLogger(__name__)

def save_original(data,digest,fmt):
    root=Path(os.environ.get('ORIGINALS_DIR','originals'));root.mkdir(parents=True,exist_ok=True)
    key=f'{digest}.{fmt}';dest=root/key
    if not dest.exists():
        fd,tmp=tempfile.mkstemp(prefix='.upload-',dir=root)
        try:
            with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(tmp,dest)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    elif sha256(dest.read_bytes()).hexdigest()!=digest:raise ValueError('Нарушена целостность ранее сохранённого оригинала.')
    return key

def existing(conn,digest):
    q=select(s.import_job.c.id,s.import_job.c.status,s.import_job.c.template).join(s.document_upload,s.document_upload.c.id==s.import_job.c.upload_id).join(s.document,s.document.c.id==s.document_upload.c.document_id).where(s.document.c.sha256==digest).order_by(s.import_job.c.id.desc()).limit(1)
    return conn.execute(q).mappings().first()

def store(data,name,reprocess=False,purpose="auto",journal_only=False):
    fmt=detect_format(data);digest=sha256(data).hexdigest();name=Path(name.replace('\\','/')).name[:500]
    with engine().connect() as conn:
        old=existing(conn,digest)
        if old and not reprocess:
            if journal_only and old['template']!='journal':raise ValueError('В этот раздел можно загрузить только журнал регистрации.')
            return {'duplicate':True,'job_id':old['id'],'status':old['status'],'template':old['template']}
    from .purpose import PURPOSES,compatible
    if purpose not in PURPOSES:raise ValueError('Неизвестное назначение.')
    result=analyze(data)
    if journal_only and result.template!='journal':raise ValueError('В этот раздел можно загрузить только журнал регистрации.')
    if not compatible(purpose,result.template):result.issue(None,None,None,'purpose_mismatch','Выбранное назначение не соответствует распознанному шаблону; требуется уточнение.','warning')
    summary=result.summary();key=f'{digest}.{fmt}'
    with engine().begin() as conn:
        # Unique SHA256 plus row lock serializes concurrent imports of identical files.
        doc_id=conn.execute(pg_insert(s.document).values(sha256=digest,byte_size=len(data),format=fmt,storage_key=key).on_conflict_do_nothing(index_elements=['sha256']).returning(s.document.c.id)).scalar_one_or_none()
        if doc_id is None:
            doc_id=conn.execute(select(s.document.c.id).where(s.document.c.sha256==digest).with_for_update()).scalar_one()
            old=existing(conn,digest)
            if old and not reprocess:
                if journal_only and old['template']!='journal':raise ValueError('В этот раздел можно загрузить только журнал регистрации.')
                return {'duplicate':True,'job_id':old['id'],'status':old['status'],'template':old['template']}
        save_original(data,digest,fmt)
        upload=conn.execute(insert(s.document_upload).values(document_id=doc_id,original_name=name).returning(s.document_upload.c.id)).scalar_one()
        status='rejected' if summary['errors'] else 'validated'
        job=conn.execute(insert(s.import_job).values(upload_id=upload,parser_version='0.4.7',template=result.template,status=status).returning(s.import_job.c.id)).scalar_one()
        if purpose!='auto':conn.execute(insert(s.job_assignment).values(job_id=job,purpose=purpose,confirmed=False))
        buf=[]
        def add(target,payload,st='review'):
            buf.append(dict(job_id=job,target=target,value=payload,status=st))
            if len(buf)>=250:conn.execute(insert(s.candidate),buf);buf.clear()
        add('summary',summary)
        for sheet,rows in result.sheets.items():
            for row,cells in rows:
                add('raw_sheet_row',dict(sheet=sheet,row=row,cells={address(row,col):c.as_json() for col,c in cells.items()}),'raw')
        for c in result.candidates:add(c['target'],c,c['status'])
        if buf:
            conn.execute(insert(s.candidate),buf)
            buf.clear()
        refs={}
        batch=[]
        for x in result.issues:
            source=None
            if x['sheet'] and x['cell']:
                k=(x['sheet'],x['cell'])
                if k not in refs:
                    orig=x['original'] or {};val=orig.get('value')
                    st=None if val is None else str(val)
                    q=pg_insert(s.source_reference).values(document_id=doc_id,sheet=k[0],cell=k[1],original_value=st,formula=orig.get('formula'),cached_value=st if orig.get('formula') else None,value_type=orig.get('type')).on_conflict_do_nothing(index_elements=['document_id','sheet','cell']).returning(s.source_reference.c.id)
                    ref=conn.execute(q).scalar_one_or_none()
                    if ref is None:ref=conn.execute(select(s.source_reference.c.id).where(s.source_reference.c.document_id==doc_id,s.source_reference.c.sheet==k[0],s.source_reference.c.cell==k[1])).scalar_one()
                    refs[k]=ref
                source=refs[k]
            batch.append(dict(job_id=job,source_id=source,severity=x['severity'],code=x['code'],message=x['message']))
            add('validation_issue',x,x['severity'])
            if len(batch)>=500:conn.execute(insert(s.issue),batch);batch.clear()
        if batch:conn.execute(insert(s.issue),batch)
        if buf:
            conn.execute(insert(s.candidate),buf)
            buf.clear()
        # Verify the exact persisted counts before committing a workbook.
        expected={'summary':1,'raw_sheet_row':summary['rows'],'validation_issue':summary['errors']+summary['warnings']}
        actual=dict(conn.execute(select(s.candidate.c.target,func.count()).where(s.candidate.c.job_id==job).group_by(s.candidate.c.target)).all())
        if any(actual.get(k,0)!=v for k,v in expected.items()) or sum(v for k,v in actual.items() if k not in expected)!=summary['candidates']:
            raise ValueError('Нарушена целостность импорта: количество сохранённых записей не совпадает с извлечёнными.')
        conn.execute(insert(s.event).values(actor='local_user',action='stage_excel',entity='import_job',entity_id=job,details={'sha256':digest,'status':status,'summary':summary}))
    return {'duplicate':False,'job_id':job,'status':status,**summary}

def list_jobs():
    j=s.import_job;u=s.document_upload;d=s.document
    with engine().connect() as c:
        return [dict(r) for r in c.execute(select(j.c.id,j.c.template,j.c.status,j.c.created_at,u.c.original_name,d.c.format,d.c.sha256).join(u,u.c.id==j.c.upload_id).join(d,d.c.id==u.c.document_id).order_by(j.c.id.desc()).limit(300)).mappings()]

def details(job_id,kind,offset,limit):
    t=s.candidate
    if kind=='issues':where=t.c.target=='validation_issue'
    elif kind=='raw':where=t.c.target=='raw_sheet_row'
    elif kind=='summary':where=t.c.target=='summary'
    elif kind=='values':where=t.c.target.not_in(['summary','raw_sheet_row','validation_issue'])
    else:raise ValueError('Неизвестный раздел импорта.')
    with engine().connect() as c:
        if not c.execute(select(s.import_job.c.id).where(s.import_job.c.id==job_id)).first():raise ValueError('Загрузка не найдена.')
        pred=(t.c.job_id==job_id)&where
        n=c.execute(select(func.count()).select_from(t).where(pred)).scalar_one()
        rows=c.execute(select(t.c.value).where(pred).order_by(t.c.id).offset(offset).limit(limit)).scalars().all()
    return {'total':n,'rows':rows}


def reprocess_job(job_id):
    j,u,d=s.import_job,s.document_upload,s.document
    with engine().connect() as c:
        row=c.execute(select(u.c.original_name,d.c.sha256,d.c.storage_key).join(j,j.c.upload_id==u.c.id).join(d,d.c.id==u.c.document_id).where(j.c.id==job_id)).mappings().one_or_none()
    if row is None:raise ValueError('Загрузка не найдена.')
    key=row['storage_key']
    if Path(key).name!=key:raise ValueError('Недопустимый ключ оригинала.')
    payload=(Path(os.environ.get('ORIGINALS_DIR','originals'))/key).read_bytes()
    if sha256(payload).hexdigest()!=row['sha256']:raise ValueError('Контрольная сумма оригинала не совпадает.')
    return store(payload,row['original_name'],reprocess=True)
