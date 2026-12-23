from pathlib import Path
from datetime import date
import logging
from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Query, Form
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from app.core import service

BASE=Path(__file__).parent
app=FastAPI(title='ГРП | Информационно-аналитическая система',version='0.7.23',docs_url=None,redoc_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','testserver'])
app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')
templates=Jinja2Templates(directory=BASE/'templates')
log=logging.getLogger(__name__)

class ObjectInput(BaseModel):
    kind:str
    name:str=Field(max_length=250)
    parent_id:int|None=Field(default=None,gt=0)
    pad:str|None=Field(default=None,max_length=250)
    object_date:date|None=None

class HierarchyInput(BaseModel):
    organization:str=Field(max_length=250)
    field:str=Field(max_length=250)
    well:str=Field(max_length=250)
    pad:str|None=Field(default=None,max_length=250)
    report_number:str|None=Field(default=None,max_length=250)
    report_date:date|None=None
    formation_temp_c:float|None=Field(default=None,allow_inf_nan=False)
    operation_key:str|None=Field(default=None,max_length=250)
    operation_date:date|None=None


class ReportCreateInput(HierarchyInput):
    pad:str=Field(min_length=1,max_length=250)
    report_number:str=Field(min_length=1,max_length=250)
    report_date:date
    formation_temp_c:float=Field(default=89,ge=-273.15,allow_inf_nan=False)


class WellReportInput(BaseModel):
    well_id:int=Field(gt=0)
    report_number:str=Field(min_length=1,max_length=250)
    report_date:date
    formation_temp_c:float=Field(default=89,ge=-273.15,allow_inf_nan=False)


class ChainNode(BaseModel):
    id:int|None=Field(default=None,gt=0)
    name:str|None=Field(default=None,max_length=250)


class ChainWell(ChainNode):
    pad:str|None=Field(default=None,max_length=250)


class ChainReport(BaseModel):
    report_number:str=Field(min_length=1,max_length=250)
    report_date:date
    formation_temp_c:float=Field(default=89,ge=-273.15,allow_inf_nan=False)


class ChainInput(BaseModel):
    organization:ChainNode
    field:ChainNode|None=None
    well:ChainWell|None=None
    report:ChainReport|None=None


@app.post('/api/objects/chain',status_code=201)
def create_chain(data:ChainInput):
    try:return {'objects':service.create_chain(**data.model_dump())}
    except ValueError as e:raise HTTPException(422,str(e)) from e


class LinkInput(BaseModel):
    operation_id:int|None=Field(default=None,gt=0)

@app.exception_handler(IntegrityError)
def integrity_error(request,exc):
    return JSONResponse(status_code=409,content={'detail':'Объект уже существует либо указан недопустимый родитель/операция другой скважины.'})

@app.exception_handler(SQLAlchemyError)
def database_error(request,exc):
    log.error('Ошибка PostgreSQL: %s; SQLSTATE=%s; route=%s',type(exc).__name__,getattr(getattr(exc,'orig',None),'sqlstate',None),request.url.path)
    return JSONResponse(status_code=503,content={'detail':'Ошибка PostgreSQL. Проверьте подключение и журнал контейнера.'})

@app.get('/',response_class=HTMLResponse)
def home(request:Request):
    return templates.TemplateResponse(request=request,name='index.html',context={'version':app.version})

@app.get('/health')
def health():
    try: service.check_health()
    except SQLAlchemyError: return JSONResponse(status_code=503,content={'status':'unavailable'})
    return {'status':'ok','version':app.version}

@app.get('/api/tree')
def tree(): return service.read_tree()

@app.post('/api/objects',status_code=201)
def create(data:ObjectInput):
    try: return {'id':service.create_object(**data.model_dump())}
    except ValueError as e: raise HTTPException(422,str(e)) from e

@app.post('/api/hierarchy',status_code=201)
def create_hierarchy(data:HierarchyInput):
    try: return {'objects':service.create_hierarchy(**data.model_dump())}
    except ValueError as e: raise HTTPException(422,str(e)) from e


@app.post('/api/reports/create',status_code=201)
def create_complete_report(data:ReportCreateInput):
    if not data.pad.strip() or not data.report_number.strip():
        raise HTTPException(422,'Заполните номер куста и номер отчёта.')
    try:return {'objects':service.create_hierarchy(**data.model_dump())}
    except ValueError as e:raise HTTPException(422,str(e)) from e


@app.post('/api/reports/for-well',status_code=201)
def create_report_for_well(data:WellReportInput):
    try:return service.create_report_for_well(**data.model_dump())
    except ValueError as e:raise HTTPException(422,str(e)) from e


@app.put('/api/reports/{report_id}/operation')
def link(report_id:int,data:LinkInput):
    try: service.link_report(report_id,data.operation_id)
    except ValueError as e: raise HTTPException(422,str(e)) from e
    return {'ok':True}

@app.get('/api/reports/{report_id}/category/{category}')
def category(report_id:int,category:str):
    try: return service.report_details(report_id,category)
    except ValueError as e: raise HTTPException(422,str(e)) from e

@app.get('/docs',response_class=HTMLResponse,include_in_schema=False)
def local_docs():
    return HTMLResponse('''<!doctype html><html lang="ru"><meta charset="utf-8"><title>API ГРП</title><link rel="stylesheet" href="/static/style.css"><main><h2>Локальная документация API v0.4</h2><p>Описание методов в формате <a href="/openapi.json">OpenAPI JSON</a>. Интерфейс не использует внешние CDN.</p><ul><li>GET /health — состояние базы</li><li>GET /api/tree — иерархия</li><li>POST /api/objects — создание объекта</li><li>POST /api/hierarchy — создание цепочки объектов одной транзакцией</li><li>PUT /api/reports/{report_id}/operation — связь отчёта и операции</li><li>GET /api/reports/{report_id}/category/{category} — чтение раздела</li><li>POST /api/charts — графики STAGING</li><li>GET /api/charts/catalog — доступные серии</li><li>POST /api/imports/{job_id}/delete — удаление загрузки после подтверждения</li></ul><p><a href="/">Вернуться в программу</a></p></main></html>''')


from app.imports import store as import_store
from app.imports.reader import MAX_BYTES

@app.post('/api/imports',status_code=201)
def stage_excel(file:UploadFile=File(...),purpose:str=Form("auto"),journal_only:bool=Form(False)):
    try:
        from app.imports.purpose import PURPOSES
        if purpose not in PURPOSES:raise ValueError("Неизвестное назначение.")
        payload=file.file.read(MAX_BYTES+1)
        if journal_only:return import_store.store(payload,file.filename or 'unnamed',purpose='journal',journal_only=True)
        return import_store.store(payload,file.filename or 'unnamed',purpose=purpose) if purpose!='auto' else import_store.store(payload,file.filename or 'unnamed')
    except (ValueError,ImportError) as e:
        raise HTTPException(422,str(e)) from e
    except SQLAlchemyError:
        raise
    except Exception as e:
        log.exception('Excel не прочитан: %s',type(e).__name__)
        raise HTTPException(422,'Excel не удалось прочитать. Проверьте формат, защиту и целостность файла.') from e
    finally:file.file.close()

@app.get('/api/imports')
def import_jobs():return import_store.list_jobs()

from app.core import upload_history

@app.get('/api/upload-history')
def upload_history_list():return upload_history.history()

@app.get('/api/test-journals/{job_id}/rows')
def test_journal_rows(job_id:int,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=200)):
    try:return upload_history.journal_rows(job_id,offset,limit)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/imports/{job_id}')
def import_details(job_id:int,kind:str='issues',offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=200)):
    try:return import_store.details(job_id,kind,offset,limit)
    except ValueError as e:raise HTTPException(422,str(e)) from e

from app.imports import review
import os
class AssignmentInput(BaseModel):
    report_id:int|None=Field(default=None,gt=0)
    purpose:str='auto'
    confirmed:bool=False
    preserve_existing:bool=False
    allow_passport_mismatch:bool=False

@app.get('/api/imports/{job_id}/assignment')
def get_assignment(job_id:int):
    try:return review.assignment(job_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.put('/api/imports/{job_id}/assignment')
def set_assignment(job_id:int,data:AssignmentInput):
    try:return review.assign(job_id,**data.model_dump())
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.post('/api/imports/{job_id}/check-assignment')
def check_assignment(job_id:int,data:AssignmentInput):
    try:
        args=(job_id,data.report_id,data.purpose,data.confirmed)
        return review.check_assignment(*args,allow_passport_mismatch=True) if data.allow_passport_mismatch else review.check_assignment(*args)
    except review.PassportMismatch as e:return {'ok':False,'passport_warning':str(e)}
    except ValueError as e:raise HTTPException(422,str(e)) from e


class PassportConfirm(BaseModel):
    confirmed:bool=False

@app.post('/api/imports/{job_id}/create-report')
def create_report_from_passport(job_id:int,data:PassportConfirm):
    if not data.confirmed:raise HTTPException(422,'Подтвердите реквизиты паспорта.')
    try:return review.create_report_from_job(job_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/imports/{job_id}/issue-groups')
def issue_groups(job_id:int):
    try:return review.groups(job_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/reports/{report_id}/preview/{category}')
def preview(report_id:int,category:str,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=200),job_id:int|None=Query(None,gt=0)):
    return review.preview(report_id,category,offset,limit,job_id)

class WarningReviewInput(BaseModel):
    job_id:int=Field(gt=0)
    decision:str
    revision:str

@app.post('/api/reports/{report_id}/warnings/{category}')
def review_section_warning(report_id:int,category:str,data:WarningReviewInput):
    try:return review.review_warning(report_id,category,data.job_id,data.decision,data.revision)
    except ValueError as e:raise HTTPException(422,str(e)) from e

class PassportChoiceInput(BaseModel):
    job_id:int=Field(gt=0)
    source:str
    revision:str
    previous:str|None=None

@app.post('/api/reports/{report_id}/passport-choice')
def choose_passport(report_id:int,data:PassportChoiceInput):
    from app.core import passport_choice
    try:return passport_choice.save(report_id,data.job_id,data.source,data.revision,data.previous)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/connection')
def connection():
    port=int(os.environ.get('HOST_DB_PORT','5433'))
    return {'host':'127.0.0.1','port':port,'database':'grp','username':'grp_viewer','jdbc':f'jdbc:postgresql://127.0.0.1:{port}/grp'}

@app.post('/api/imports/{job_id}/reprocess',status_code=201)
def reprocess(job_id:int):
    try:return import_store.reprocess_job(job_id)
    except (ValueError,OSError) as e:raise HTTPException(422,'Не удалось повторно обработать сохранённый оригинал. Проверьте журнал.') from e

from app.core import charts, maintenance, extended_charts
from typing import Literal
class ChartInput(BaseModel):
    kind:str
    well_id:int|None=Field(default=None,gt=0)
    operation_id:int|None=Field(default=None,gt=0)
    stage:int|None=Field(default=None,ge=0,le=9999)
    date_from:date|None=None
    date_to:date|None=None
    water_parameter:str|None=None
    field_id:int|None=Field(default=None,gt=0)
    report_id:int|None=Field(default=None,gt=0)
    norm_id:str|None=Field(default=None,max_length=100)
    norm_confirmed:bool=False
    hydration_min:float=Field(default=20,ge=0,allow_inf_nan=False)
    reference_id:str|None=None
    tolerance_mode:Literal['columns','absolute','percent']='columns'
    tolerance:float|None=Field(default=None,gt=0,allow_inf_nan=False)
    history_ids:list[str]=Field(default_factory=list,max_length=100)
    confirmed_brookfield:bool=False
    threshold:float|None=Field(default=None,ge=0,allow_inf_nan=False)
    hold:float|None=Field(default=None,gt=0,allow_inf_nan=False)
    shear:float|None=Field(default=None,ge=0,allow_inf_nan=False)
    x:str|None=None
    y:str|None=None
    selected:list[str]|None=Field(default=None,max_length=1000)
    custom_mode:Literal['scatter','line']='scatter'
    source:str|None=Field(default=None,max_length=500)
    breakdown_source:Literal['measurements','journal']='measurements'

@app.post('/api/charts')
def chart(data:ChartInput):
    params=data.model_dump();field=params.pop('field_id');report=params.pop('report_id')
    scope={k:params.pop(k) for k in ('well_id','operation_id','date_from','date_to')}
    stage=params.pop('stage');water_parameter=params.pop('water_parameter')
    mode=params.pop('breakdown_source')
    norm=params.pop('norm_id');confirmed=params.pop('norm_confirmed')
    try:
        if scope['date_from'] and scope['date_to'] and scope['date_from']>scope['date_to']:raise ValueError('Дата начала позже даты окончания.')
        if params['kind'] in extended_charts.WATER_KINDS:return extended_charts.water(params['kind'],field,report_id=report,water_parameter=water_parameter,**scope)
        if params['kind'] in extended_charts.SPECS:return extended_charts.operation(params['kind'],field,report_id=report,stage=stage,**scope)
        if params['kind'] not in ('season','mineral_hydration','hydration','temperature','stability','sst','breakdown','rcp','custom'):raise ValueError('Неизвестный график.')
        if norm and params['kind'] not in ('hydration','stability'):raise ValueError('Норматив доступен для гидратации и стабильности.')
        if params['kind']=='breakdown' and mode=='journal':return charts.build_journal_breakdown(charts.journal_breakdown(field,report,**{k:v for k,v in scope.items() if v is not None}),params['threshold'])
        return requirements.with_norm(charts.build(charts.load(field,report,**{k:v for k,v in scope.items() if v is not None}),**params),params['kind'],norm,confirmed)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/charts/catalog')
def chart_catalog(field_id:int|None=Query(None,gt=0),report_id:int|None=Query(None,gt=0),well_id:int|None=Query(None,gt=0),operation_id:int|None=Query(None,gt=0),date_from:date|None=None,date_to:date|None=None):
    try:
        data=charts.load(field_id,report_id,well_id,operation_id,date_from,date_to)
        built=charts.build(data,'custom',x='elapsed_min',y='viscosity_mpas',selected=[])
        return {'catalog':built['catalog'],'norms':requirements.catalog()['markers'],'fields':built['fields'],'sources':sorted({w['source'] for w in data['water'] if w['source']}),'notes':data['notes']}
    except ValueError as e:raise HTTPException(422,str(e)) from e

class DeleteInput(BaseModel):
    confirmation:Literal['УДАЛИТЬ']

@app.post('/api/imports/{job_id}/delete')
def remove_job(job_id:int,data:DeleteInput):
    try:return maintenance.delete_job(job_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.post('/api/objects/{kind}/{object_id}/delete')
def remove_object(kind:str,object_id:int,data:DeleteInput):
    try:return maintenance.delete_report(object_id) if kind=='report' else maintenance.delete_empty(kind,object_id)
    except IntegrityError as e:raise HTTPException(409,'Есть связанные записи. Сначала удалите или отвяжите их.') from e
    except ValueError as e:raise HTTPException(422,str(e)) from e


class NoteInput(BaseModel):
    field:Literal['description','operations_description']
    value:str=Field(max_length=20000)

@app.put('/api/objects/{kind}/{object_id}/note')
def note(kind:str,object_id:int,data:NoteInput):
    try:return service.save_note(kind,object_id,**data.model_dump())
    except ValueError as e:raise HTTPException(422,str(e)) from e


class DescriptionRow(BaseModel):
    parameter:str=Field(max_length=250)
    value:str=Field(max_length=2000)
    unit:str=Field(max_length=100)

class WellDescriptionInput(BaseModel):
    description:str=Field(max_length=50000)
    rows:list[DescriptionRow]=Field(max_length=100)
    previous_description:str=Field(max_length=50000)
    previous_rows:list[DescriptionRow]=Field(max_length=100)

@app.put('/api/wells/{well_id}/description')
def well_description(well_id:int,data:WellDescriptionInput):
    try:return service.save_well_description(well_id,**data.model_dump())
    except ValueError as e:raise HTTPException(422,str(e)) from e


def stream_document_archive(builder,key):
    from fastapi.responses import StreamingResponse
    from urllib.parse import quote
    try:name,archive=builder(key)
    except OSError as e:raise HTTPException(404,'Один из оригиналов отсутствует или нет прикреплённых документов.') from e
    except ValueError as e:raise HTTPException(409,str(e)) from e
    def chunks():
        try:
            while chunk:=archive.read(1024*1024):yield chunk
        finally:archive.close()
    return StreamingResponse(chunks(),media_type='application/zip',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe=''),'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

@app.get('/api/reports/{report_id}/documents/archive')
def documents_archive(report_id:int):
    from app.core.document_bundle import build
    return stream_document_archive(build,report_id)

@app.get('/api/wells/{well_id}/input-documents/archive')
def input_documents_archive(well_id:int):
    from app.core.document_bundle import build_input_control
    return stream_document_archive(build_input_control,well_id)

@app.get('/api/wells/{well_id}/lab-documents/archive')
def lab_documents_archive(well_id:int):
    from app.core.document_bundle import build_lab_documents
    return stream_document_archive(build_lab_documents,well_id)


class ArchiveItem(BaseModel):
    kind: str
    id: int = Field(gt=0)
    document_id: int | None = None

class ArchiveSelection(BaseModel):
    items: list[ArchiveItem] = Field(min_length=1,max_length=5000)

@app.post('/api/documents/archive')
def selected_documents_archive(body:ArchiveSelection):
    from app.core.document_bundle import build_selection
    return stream_document_archive(build_selection,body.items)


@app.get('/api/imports/{job_id}/original')
def original(job_id:int):
    from app.core.db import engine
    from app.core import schema as s
    from sqlalchemy import select
    from hashlib import sha256
    from urllib.parse import quote
    j,u,d=s.import_job,s.document_upload,s.document
    with engine().connect() as c:
        row=c.execute(select(u.c.original_name,d.c.sha256,d.c.storage_key).join(j,j.c.upload_id==u.c.id).join(d,d.c.id==u.c.document_id).where(j.c.id==job_id)).mappings().one_or_none()
    if row is None:raise HTTPException(404,'Загрузка не найдена.')
    key=row['storage_key']
    if Path(key).name!=key:raise HTTPException(409,'Недопустимый ключ оригинала.')
    try:payload=(Path(os.environ.get('ORIGINALS_DIR','originals'))/key).read_bytes()
    except OSError as e:raise HTTPException(404,'Оригинал отсутствует.') from e
    if sha256(payload).hexdigest()!=row['sha256']:raise HTTPException(409,'Контрольная сумма оригинала не совпадает.')
    return Response(payload,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(row['original_name'],safe=''),'X-Content-Type-Options':'nosniff'})

from app.core import db_management
from fastapi.responses import FileResponse

class ResetInput(BaseModel):
    confirmation:Literal['ОЧИСТИТЬ GRP']
    counts:dict[str,int]

@app.get('/api/maintenance/overview')
def maintenance_overview():return db_management.overview()

@app.get('/api/maintenance/records')
def maintenance_records(kind:str='upload',offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=200)):
    try:return db_management.inventory(kind,offset,limit)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.post('/api/maintenance/reset')
def maintenance_reset(data:ResetInput):
    try:return db_management.reset(data.counts)
    except ValueError as e:raise HTTPException(409,str(e)) from e

@app.get('/api/maintenance/backup/{token}')
def maintenance_backup(token:str):
    try:path=db_management.backup_file(token)
    except ValueError as e:raise HTTPException(404,str(e)) from e
    return FileResponse(path,filename='GRP_before_reset_'+token+'.dump',media_type='application/octet-stream')

from app.imports import templates as import_templates

@app.get('/api/import-templates')
def import_template_catalog():return import_templates.catalog()

@app.get('/api/import-templates/archive')
def import_template_archive():
    from io import BytesIO
    from zipfile import ZipFile, ZIP_DEFLATED
    buffer=BytesIO()
    with ZipFile(buffer,'w',compression=ZIP_DEFLATED) as archive:
        for row in import_templates.catalog():
            filename,payload=import_templates.workbook(row['id'])
            archive.writestr(filename,payload)
    return Response(buffer.getvalue(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="GRP_templates.zip"','X-Content-Type-Options':'nosniff'})

@app.get('/api/import-templates/{key}')
def import_template_download(key:str):
    from urllib.parse import quote
    try:filename,payload=import_templates.workbook(key)
    except ValueError as e:raise HTTPException(404,str(e)) from e
    return Response(payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(filename,safe=''),'X-Content-Type-Options':'nosniff'})

# PDF is an attachment to the exact report (well, date, revision), not an Excel import.
from app.core import report_pdf

@app.post('/api/import-pdf-check')
def pdf_check(file:UploadFile=File(...)):
    try:
        payload=file.file.read(report_pdf.MAX_BYTES+1)
        if len(payload)>report_pdf.MAX_BYTES:raise HTTPException(413,'PDF превышает 50 МиБ.')
        return {'ok':True,'name':report_pdf.check_pdf(payload,file.filename)}
    except ValueError as e:raise HTTPException(422,str(e)) from e
    finally:file.file.close()


@app.get('/api/reports/{report_id}/pdf')
def pdf_info(report_id:int):
    row=report_pdf.metadata(report_id)
    return {'attached':bool(row), 'name':row['name'] if row else None,'size':row['byte_size'] if row else None,'document_id':row['id'] if row else None}

@app.post('/api/reports/{report_id}/pdf')
def pdf_attach(report_id:int,file:UploadFile=File(...),replace:bool=Form(False)):
    try:
        payload=file.file.read(report_pdf.MAX_BYTES+1)
        if len(payload)>report_pdf.MAX_BYTES:raise HTTPException(413,'PDF превышает 50 МиБ.')
        return report_pdf.attach(report_id,payload,file.filename,replace)
    except ValueError as e:raise HTTPException(422,str(e)) from e
    finally:file.file.close()

@app.get('/api/reports/{report_id}/pdf/view')
def pdf_view(report_id:int,download:bool=False):
    from urllib.parse import quote
    try:name,payload=report_pdf.read(report_id)
    except OSError as e:raise HTTPException(404,'PDF не найден.') from e
    except ValueError as e:raise HTTPException(409,str(e)) from e
    return Response(payload,media_type='application/pdf',headers={'Content-Disposition':('attachment' if download else 'inline')+"; filename*=UTF-8''"+quote(name,safe=''),'X-Content-Type-Options':'nosniff','Cache-Control':'no-store','Content-Security-Policy':"frame-ancestors 'self'"})

class PDFDetachInput(DeleteInput):
    expected_document_id:int|None=Field(default=None,gt=0)

@app.post('/api/reports/{report_id}/pdf/detach')
def pdf_detach(report_id:int,data:PDFDetachInput):
    try:return report_pdf.detach(report_id,expected_document_id=data.expected_document_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e


class DisplayNameInput(BaseModel):
    value:str=Field(max_length=250)

@app.put('/api/objects/{kind}/{object_id}/display-name')
def display_name(kind:str,object_id:int,data:DisplayNameInput):
    try:return service.save_display_name(kind,object_id,data.value)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/objects/{kind}/{object_id}/empty-branch')
def empty_branch(kind:str,object_id:int):
    try:return maintenance.preview_empty_branch(kind,object_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e

class BranchDeleteInput(DeleteInput):
    token:str=Field(pattern=r'^[0-9a-f]{64}$')

@app.post('/api/objects/{kind}/{object_id}/delete-empty-branch')
def remove_empty_branch(kind:str,object_id:int,data:BranchDeleteInput):
    try:return maintenance.delete_empty_branch(kind,object_id,data.token)
    except IntegrityError as e:raise HTTPException(409,'В ветке есть связанные данные. Ничего не удалено.') from e
    except ValueError as e:raise HTTPException(409,str(e)) from e

# New confirmation flow; legacy guarded endpoints remain available for compatibility.
from app.core import scoped_delete

@app.get('/api/maintenance/delete-plan/{kind}/{object_id}')
def scoped_delete_preview(kind:str,object_id:int):
    try:return scoped_delete.preview(kind,object_id)
    except ValueError as e:raise HTTPException(409,str(e)) from e

@app.post('/api/maintenance/delete-plan/{kind}/{object_id}')
def scoped_delete_apply(kind:str,object_id:int,data:BranchDeleteInput):
    try:return scoped_delete.remove(kind,object_id,data.token)
    except IntegrityError as e:raise HTTPException(409,'Есть непредусмотренные связанные записи. Ничего не удалено.') from e
    except ValueError as e:raise HTTPException(409,str(e)) from e

from app.core.workflow import router as workflow_router
app.include_router(workflow_router)

from app.core import requirements

@app.get('/api/requirements')
def reference_requirements():return requirements.catalog()

from app.core.water_registry import router as water_registry_router
app.include_router(water_registry_router)

from app.core.import_library import router as import_library_router
app.include_router(import_library_router)

from app.core.bundle_import import router as bundle_import_router
app.include_router(bundle_import_router)

from app.core.document_review import router as document_review_router
app.include_router(document_review_router)

from app.core.import_detect import router as import_detect_router
app.include_router(import_detect_router)
