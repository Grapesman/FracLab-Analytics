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
app=FastAPI(title='ГРП | Информационно-аналитическая система',version='0.4.2',docs_url=None,redoc_url=None)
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


class LinkInput(BaseModel):
    operation_id:int|None=Field(default=None,gt=0)

@app.exception_handler(IntegrityError)
def integrity_error(request,exc):
    return JSONResponse(status_code=409,content={'detail':'Объект уже существует либо указан недопустимый родитель/операция другой скважины.'})

@app.exception_handler(SQLAlchemyError)
def database_error(request,exc):
    log.error('Ошибка PostgreSQL: %s',type(exc).__name__)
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
def stage_excel(file:UploadFile=File(...),purpose:str=Form("auto")):
    try:
        from app.imports.purpose import PURPOSES
        if purpose not in PURPOSES:raise ValueError("Неизвестное назначение.")
        payload=file.file.read(MAX_BYTES+1)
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

@app.get('/api/imports/{job_id}/assignment')
def get_assignment(job_id:int):
    try:return review.assignment(job_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.put('/api/imports/{job_id}/assignment')
def set_assignment(job_id:int,data:AssignmentInput):
    try:return review.assign(job_id,**data.model_dump())
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/imports/{job_id}/issue-groups')
def issue_groups(job_id:int):
    try:return review.groups(job_id)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/reports/{report_id}/preview/{category}')
def preview(report_id:int,category:str,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=200),job_id:int|None=Query(None,gt=0)):
    return review.preview(report_id,category,offset,limit,job_id)

@app.get('/api/connection')
def connection():
    port=int(os.environ.get('HOST_DB_PORT','5433'))
    return {'host':'127.0.0.1','port':port,'database':'grp','username':'grp_viewer','jdbc':f'jdbc:postgresql://127.0.0.1:{port}/grp'}

@app.post('/api/imports/{job_id}/reprocess',status_code=201)
def reprocess(job_id:int):
    try:return import_store.reprocess_job(job_id)
    except (ValueError,OSError) as e:raise HTTPException(422,'Не удалось повторно обработать сохранённый оригинал. Проверьте журнал.') from e

from app.core import charts, maintenance
from typing import Literal
class ChartInput(BaseModel):
    kind:Literal['season','mineral_hydration','hydration','temperature','stability','sst','breakdown','rcp','custom']
    field_id:int|None=Field(default=None,gt=0)
    report_id:int|None=Field(default=None,gt=0)
    confirmed_brookfield:bool=False
    threshold:float|None=Field(default=None,ge=0,allow_inf_nan=False)
    hold:float|None=Field(default=None,gt=0,allow_inf_nan=False)
    shear:float|None=Field(default=None,ge=0,allow_inf_nan=False)
    x:str|None=None
    y:str|None=None
    selected:list[str]|None=Field(default=None,max_length=1000)
    custom_mode:Literal['scatter','line']='scatter'
    source:str|None=Field(default=None,max_length=500)

@app.post('/api/charts')
def chart(data:ChartInput):
    params=data.model_dump();field=params.pop('field_id');report=params.pop('report_id')
    try:return charts.build(charts.load(field,report),**params)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@app.get('/api/charts/catalog')
def chart_catalog(field_id:int|None=Query(None,gt=0),report_id:int|None=Query(None,gt=0)):
    try:
        data=charts.load(field_id,report_id)
        built=charts.build(data,'custom',x='elapsed_min',y='viscosity_mpas',selected=[])
        return {'catalog':built['catalog'],'fields':built['fields'],'sources':sorted({w['source'] for w in data['water'] if w['source']}),'notes':data['notes']}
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

@app.get('/api/import-templates/{key}')
def import_template_download(key:str):
    from urllib.parse import quote
    try:filename,payload=import_templates.workbook(key)
    except ValueError as e:raise HTTPException(404,str(e)) from e
    return Response(payload,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(filename,safe=''),'X-Content-Type-Options':'nosniff'})
