"""Original field documents are separate from laboratory imports."""
from hashlib import sha256
from pathlib import Path
from urllib.parse import quote
import os
from fastapi import APIRouter, UploadFile, Form, HTTPException
from pydantic import BaseModel, Field
from fastapi.responses import Response
from sqlalchemy import select, insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from . import schema as s, stage_templates as st
from .db import engine
from .report_pdf import check_pdf, MAX_BYTES
from app.imports.reader import detect_format
from app.imports.store import save_original

router=APIRouter()
sections=set(st.SECTIONS)
f,d,o=s.stage_file,s.document,s.frac_operation

def validate(data,name):
    ext=Path(name).suffix.lower()[1:]
    if not data or len(data)>MAX_BYTES:
        raise ValueError('Пустой файл или превышен лимит 50 МиБ.')
    if ext=='pdf':
        check_pdf(data,name)
    elif ext in ('txt','csv'):
        if b'\x00' in data:
            raise ValueError('Нужен текст UTF-8 или Windows-1251.')
        try:data.decode('utf-8-sig')
        except UnicodeDecodeError:data.decode('cp1251')
    elif ext not in ('xlsx','xlsm','xlsb','xls') or detect_format(data)!=ext:
        raise ValueError('Допустимы PDF, Excel, TXT и CSV. Проверьте расширение.')
    return ext

class StageInput(BaseModel):
    number:int=Field(ge=1,le=9999)

def context(c,well,operation,stage,lock=False):
    w,field,org=s.well,s.field,s.organization
    q=select(org.c.name.label('organization'),field.c.name.label('field'),w.c.number.label('well'),
             w.c.pad.label('pad'),o.c.operation_key.label('operation')).select_from(o).join(w,w.c.id==o.c.well_id).join(field,field.c.id==w.c.field_id).join(org,org.c.id==field.c.organization_id).where(o.c.id==operation,o.c.well_id==well)
    if lock:q=q.with_for_update(of=o)
    row=c.execute(q).mappings().one_or_none()
    if not row:raise HTTPException(404,'Операция не найдена на этой скважине.')
    return {**dict(row),'pad':row['pad'] or '', 'stage':stage}

def response_file(name,payload,media_type):
    return Response(payload,media_type=media_type,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe='')})

@router.get('/api/workflow/demo.zip')
def demo_pack():
    from .extended_demo import archive, NEW
    return response_file('FracLab-DEMO-v0.7.20.zip',archive(include_common=True,edition=NEW),'application/zip')

class DemoLoadInput(BaseModel):
    confirm:bool=False

@router.post('/api/workflow/demo/load')
def load_demo(body:DemoLoadInput):
    if not body.confirm:raise HTTPException(422,'Подтвердите создание отдельной демонстрационной скважины.')
    from .extended_demo import sources_with_common, NEW
    return load_extended_demo(sources_with_common(NEW),NEW)

def load_demo_sources(sources,ctx,report_number):
    from . import service,water_registry,report_pdf
    from app.imports import store,review
    from io import BytesIO
    # Prepare the complete deterministic logical package before creating objects.
    with engine().begin() as c:
        values=service.prepare_hierarchy(organization=ctx['organization'],field=ctx['field'],well=ctx['well'],
            pad=ctx['pad'],report_number=report_number,report_date=st.DEMO_DATE,formation_temp_c=85,
            operation_key=ctx['operation'],operation_date=st.DEMO_DATE)
        hierarchy=service.write_hierarchy(c,values)
        if hierarchy['organization']['status']!='created':
            raise HTTPException(409,'Демонстрационное ДО этой версии уже существует. Откройте его в дереве; повторная загрузка не выполняется.')
    well=hierarchy['well']['id'];operation=hierarchy['operation']['id'];report=hierarchy['report']['id']
    create_stage(well,operation,StageInput(number=ctx['stage']))
    results=[]
    for src in sources:
        name,payload=src['filename'],src['data']
        try:
            if src['kind']=='water':
                r=water_registry.upload(UploadFile(filename=name,file=BytesIO(payload)),well_id=well)
            elif src['kind']=='lab_pdf':
                r=report_pdf.attach(report,payload,name)
            elif src['kind']=='lab':
                purpose=Path(name).stem
                r=store.store(payload,name,purpose=purpose,journal_only=purpose=='journal')
                if r['status']!='validated':raise ValueError('Лабораторный пример не прошёл проверку.')
                if purpose!='journal':review.assign(r['job_id'],report,purpose,True,preserve_existing=True)
            else:r=attach_bytes(well,operation,name,payload,src['section'],ctx['stage'],src['leaf'])
            results.append({'filename':name,'ok':True})
        except (ValueError,HTTPException) as exc:
            results.append({'filename':name,'ok':False,'message':str(exc.detail if isinstance(exc,HTTPException) else exc)})
        except Exception:
            # Other files can still be tried; the partial demo is visibly isolated.
            results.append({'filename':name,'ok':False,'message':'Ошибка сохранения. Проверьте подключения и журнал приложения.'})
    return {'ok':all(x['ok'] for x in results),'well_id':well,'operation_id':operation,'stage':ctx['stage'],'report_id':report,
        'loaded':sum(x['ok'] for x in results),'total':len(results),'results':results}

def load_extended_demo(sources,edition='077'):
    from . import service,water_registry,report_pdf,extended_demo as ex
    from app.imports import store,review
    from io import BytesIO
    ctx=ex.context(edition);reports={}
    with engine().begin() as c:
        for i,day in enumerate(ex.DATES):
            v=service.prepare_hierarchy(ctx['organization'],ctx['field'],ctx['well'],ctx['pad'],
                 ex.report_number(day,edition),day,85,ctx['operation'],ex.DATES[-1])
            h=service.write_hierarchy(c,v)
            if i==0 and h['organization']['status']!='created':
                raise HTTPException(409,'Демонстрационное ДО этой версии уже существует.')
            reports[day.isoformat()]=h['report']['id']
    well=h['well']['id'];operation=h['operation']['id']
    create_stage(well,operation,StageInput(number=ctx['stage']))
    service.save_well_description(well,'СИНТЕТИЧЕСКАЯ скважина для проверки интерфейса. Не использовать для инженерных решений.',[
        {'parameter':k,'value':str(v),'unit':u} for k,v,u in [('Пласт','ДЕМО',''),('Пластовая температура',85,'°C'),('Измеренная глубина',3000,'м'),('Вертикальная глубина',2880,'м'),('Куст',ctx['pad'],''),('Месторождение',ctx['field'],''),('Скважина',ctx['well'],''),('Операция',ctx['operation'],''),('Стадия',1,''),('Тип данных','СИНТЕТИКА','')]
    ],'',[])
    results=[]
    for src in sources:
        name,payload=src['filename'],src['data']
        try:
            if src['kind']=='water':water_registry.upload(UploadFile(filename=name,file=BytesIO(payload)),well_id=well)
            elif src['kind']=='lab_pdf':report_pdf.attach(reports[src['report_date']],payload,name)
            elif src['kind']=='lab':
                purpose=src['purpose']
                r=store.store(payload,name,purpose=purpose,journal_only=purpose=='journal')
                if r['status']!='validated':raise ValueError('Лабораторный пример не прошёл проверку.')
                if purpose!='journal':review.assign(r['job_id'],reports[src['report_date']],purpose,True,preserve_existing=True)
            else:attach_bytes(well,operation,name,payload,src['section'],src.get('stage',ctx['stage']),src['leaf'])
            results.append({'filename':name,'ok':True})
        except (ValueError,HTTPException) as e:
            results.append({'filename':name,'ok':False,'message':str(e.detail if isinstance(e,HTTPException) else e)})
        except Exception:
            import logging
            logging.exception('Demo import failed')
            results.append({'filename':name,'ok':False,'message':'Ошибка сохранения. Проверьте журнал приложения.'})
    return {'ok':all(x['ok'] for x in results),'well_id':well,'operation_id':operation,'stage':ctx['stage'],
            'report_id':reports[ex.DATES[-1].isoformat()],'report_ids':list(reports.values()),
            'total':len(results),'loaded':sum(x['ok'] for x in results),'results':results}

@router.get('/api/wells/{well}/operations/{operation}/template')
def operation_template(well:int,operation:int,section:str,stage:int=0):
    if section not in sections or not 0<=stage<=9999:raise HTTPException(422,'Выберите корректный раздел и стадию.')
    with engine().connect() as c:
        ctx=context(c,well,operation,stage)
    # A blank template for a test object is marked synthetic, even before filling.
    name,payload=st.book(section,ctx,False)
    return response_file(name,payload,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@router.post('/api/wells/{well}/operations/{operation}/stages')
def create_stage(well:int,operation:int,body:StageInput):
    with engine().begin() as c:
        if not c.scalar(select(o.c.id).where(o.c.id==operation,o.c.well_id==well).with_for_update()):
            raise HTTPException(404,'Операция не найдена на этой скважине.')
        key=c.scalar(pg_insert(s.frac_stage).values(operation_id=operation,number=body.number).on_conflict_do_nothing().returning(s.frac_stage.c.id))
        if key:
            c.execute(insert(s.event).values(actor='local_user',action='create_stage',entity='frac_stage',entity_id=key,details=dict(operation=operation,number=body.number)))
    return {'number':body.number,'duplicate':key is None}

def _reject(well,operation,stage,section,leaf,name,message):
    # Only the metadata of the rejected attempt is retained; no invalid original
    # or unverified rows are attached. Audit events survive scoped deletion.
    try:
        with engine().begin() as c:
            context(c,well,operation,stage)
            c.execute(insert(s.event).values(actor='local_user',action='reject_operation_file',
                entity='operation',entity_id=operation,details={'stage':stage,'section':section,
                'leaf':leaf or '', 'name':name[:500], 'message':str(message)[:2000]}))
    except HTTPException:
        pass

@router.get('/api/wells/{well}/operations/{operation}/issues')
def rejected_files(well:int,operation:int,stage:int,section:str,leaf:str=''):
    if section not in sections or not 0<=stage<=9999:raise HTTPException(422,'Выберите раздел и стадию.')
    with engine().connect() as c:
        context(c,well,operation,stage)
        e=s.event
        q=select(e.c.occurred_at,e.c.details).where(e.c.action=='reject_operation_file',e.c.entity=='operation',
            e.c.entity_id==operation,e.c.details['stage'].astext==str(stage),e.c.details['section'].astext==section)
        if leaf and leaf!='documents':q=q.where(e.c.details['leaf'].astext==leaf)
        return {'attempts':[dict(x) for x in c.execute(q.order_by(e.c.id.desc()).limit(20)).mappings()]}

def inspect_file(name,payload,section,stage,leaf):
    if section not in sections or not 0<=stage<=9999 or not name or len(name)>500 or any(ord(x)<32 for x in name):
        raise ValueError('Проверьте раздел, стадию и имя документа.')
    if leaf and leaf not in set(st.SECTIONS[section][2])|{'documents'}:
        raise ValueError('Неизвестный подраздел.')
    try:
        ext=validate(payload,name)
        dataset=st.parse(payload,section) if ext in ('xlsx','xlsm') else None
    except ValueError:raise
    except Exception as e:raise ValueError('Не удалось прочитать документ.') from e
    if dataset and leaf and leaf!='documents' and not any(t['name']==leaf and t['rows'] for t in dataset['tables']):
        raise ValueError(f'В выбранном подразделе «{leaf}» нет строк. Заполните лист либо загрузите файл на уровне этапа.')
    return ext,dataset

def check_context(dataset,ctx):
    if dataset and dataset['context']!=ctx:
        differences=[f'{h}: в Excel «{dataset["context"][k]}», в базе «{ctx[k]}»' for h,k in st.META_FIELDS if dataset['context'][k]!=ctx[k]]
        raise ValueError('Паспорт не совпадает с выбранной веткой. '+'; '.join(differences)+'.')

@router.post('/api/wells/{well}/operations/{operation}/files/check')
def check_file(well:int,operation:int,file:UploadFile,section:str=Form(),stage:int=Form(ge=0,le=9999),leaf:str=Form('')):
    # Read-only: do not create an object, original, dataset or audit record.
    try:
        name=Path((file.filename or '').replace(chr(92),'/')).name
        ext,dataset=inspect_file(name,file.file.read(MAX_BYTES+1),section,stage,leaf)
        with engine().connect() as c:check_context(dataset,context(c,well,operation,stage))
        return {'structured':dataset is not None,'section':section,'rows':dataset['row_count'] if dataset else 0,
            'version':dataset['version'] if dataset else None,'synthetic':dataset['synthetic'] if dataset else False,
            'tables':st.dataset_summary(dataset)['tables'] if dataset else {},
            'warnings':dataset.get('warnings',[]) if dataset else []}
    except ValueError as e:raise HTTPException(422,str(e)) from e
    finally:file.file.close()

@router.post('/api/wells/{well}/operations/{operation}/files')
def attach(well:int,operation:int,file:UploadFile,section:str=Form(),stage:int=Form(ge=0,le=9999),leaf:str=Form('')):
    try:return attach_bytes(well,operation,file.filename,file.file.read(MAX_BYTES+1),section,stage,leaf)
    finally:file.file.close()

def attach_bytes(well,operation,filename,payload,section,stage,leaf=''):
    name=Path((filename or '').replace('\\','/')).name
    try:
        ext,dataset=inspect_file(name,payload,section,stage,leaf)
        digest=sha256(payload).hexdigest()
        with engine().begin() as c:
            ctx=context(c,well,operation,stage,lock=True)
            check_context(dataset,ctx)
            c.execute(pg_insert(s.frac_stage).values(operation_id=operation,number=stage).on_conflict_do_nothing())
            c.execute(pg_insert(d).values(sha256=digest,storage_key=digest+'.'+ext,format=ext,
                       byte_size=len(payload)).on_conflict_do_nothing(index_elements=['sha256']))
            doc=c.execute(select(d).where(d.c.sha256==digest).with_for_update()).one()
            chosen_leaf=None if dataset or leaf=='documents' else leaf or None
            save_original(payload,digest,doc.format)
            key=c.scalar(pg_insert(f).values(operation_id=operation,document_id=doc.id,stage=stage,
                         section=section,original_name=name,leaf=chosen_leaf).on_conflict_do_nothing().returning(f.c.id))
            duplicate=key is None
            if key:
                c.execute(insert(s.event).values(actor='local_user',action='attach_stage_file',entity='stage_file',
                    entity_id=key,details=dict(operation=operation,well=well,stage=stage,section=section,leaf=chosen_leaf,name=name,sha256=digest)))
            if duplicate:
                old=c.execute(select(f.c.id,f.c.leaf).where(f.c.operation_id==operation,f.c.stage==stage,f.c.section==section,f.c.document_id==doc.id)).one()
                key=old.id
                if not dataset and chosen_leaf is not None and old.leaf!=chosen_leaf:
                    raise ValueError('Этот оригинал уже прикреплён к другому подразделу или к исходным документам. Сначала удалите прежнюю привязку, если нужно изменить подраздел.')
            if dataset:
                ds=s.operation_dataset
                new=c.scalar(pg_insert(ds).values(stage_file_id=key,template_version=dataset['version'],
                    synthetic=dataset['synthetic'],row_count=dataset['row_count'],payload=dataset,
                    summary=st.dataset_summary(dataset)).on_conflict_do_nothing().returning(ds.c.id))
                if new:c.execute(insert(s.event).values(actor='local_user',action='import_operation_dataset',entity='operation_dataset',
                    entity_id=new,details=dict(stage_file_id=key,rows=dataset['row_count'],synthetic=dataset['synthetic'],section=section)))
        return {'duplicate':duplicate,'id':key,'structured':dataset is not None,'rows':dataset['row_count'] if dataset else 0,
            'synthetic':dataset['synthetic'] if dataset else False,'warnings':len(dataset.get('warnings',[])) if dataset else 0}
    except ValueError as e:
        _reject(well,operation,stage,section,leaf,name,str(e))
        raise HTTPException(422,str(e)) from e

def get_dataset(key):
    with engine().connect() as c:
        data=c.scalar(select(s.operation_dataset.c.payload).where(s.operation_dataset.c.stage_file_id==key))
    if data is None:raise HTTPException(404,'Структурированные данные не загружены.')
    return data

@router.get('/api/stage-files/{key}/dataset')
def dataset_view(key:int):
    return get_dataset(key)

@router.get('/api/stage-files/{key}/dataset/table')
def dataset_table(key:int,sheet:str,offset:int=0,limit:int=50,q:str=''):
    if not 0<=offset<=10000 or not 1<=limit<=200 or len(q)>250:raise HTTPException(422,'Проверьте параметры просмотра.')
    data=get_dataset(key)
    table=next((x for x in data['tables'] if x['name']==sheet),None)
    if not table:raise HTTPException(404,'Лист не входит в эту загрузку.')
    query=q.strip().casefold()
    rows=[r for r in table['rows'] if not query or any(query in str(v).casefold() for v in r['values'] if v is not None)]
    return dict(name=sheet,columns=table['columns'],types=table['types'],rows=rows[offset:offset+limit],total=len(rows),unfiltered=len(table['rows']),
        version=data['version'],synthetic=data['synthetic'],warnings=[x for x in data.get('warnings',[]) if x['sheet']==sheet])

@router.get('/api/stage-files/{key}/dataset/chart')
def dataset_chart(key:int,sheet:str,channel:int):
    try:return st.chart(get_dataset(key),sheet,channel)
    except ValueError as e:raise HTTPException(422,str(e)) from e

def original(key:int):
    with engine().connect() as c:
        row=c.execute(select(f.c.original_name,d.c.storage_key,d.c.sha256,d.c.format).join_from(f,d).where(f.c.id==key)).one_or_none()
    if not row or row.storage_key!=row.sha256+'.'+row.format or not row.format.isalnum():
        raise HTTPException(404,'Документ недоступен.')
    try:data=(Path(os.getenv('ORIGINALS_DIR','originals'))/row.storage_key).read_bytes()
    except OSError:raise HTTPException(404,'Нет оригинала в хранилище.')
    if sha256(data).hexdigest()!=row.sha256:raise HTTPException(409,'Нарушена целостность оригинала.')
    return row.original_name,data

@router.get('/api/stage-files/{key}')
def download(key:int):
    name,data=original(key)
    return Response(data,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe='')})

def telemetry(data,channel):
    from math import isfinite
    from io import StringIO
    if len(data)>16*1024*1024:
        raise ValueError('Предпросмотр доступен для файлов до 16 МиБ.')
    try:text=data.decode('utf-8-sig')
    except UnicodeDecodeError:text=data.decode('cp1251')
    lines=StringIO(text)
    names=lines.readline().strip('\r\n').split('\t')
    units=lines.readline().strip('\r\n').split('\t')
    if not 2<=len(names)<=512 or len(names)!=len(units) or names[0].strip().lower()!='время' or units[0].strip().lower()!='мин':
        raise ValueError('Ожидается TXT с табуляцией, заголовками, единицами и временем в минутах.')
    labels=[n+' · '+u for n,u in zip(names,units)]
    if not 1<=channel<len(names):raise ValueError('Канал отсутствует.')
    points=[]
    for i,line in enumerate(lines,3):
        if not line.strip():continue
        row=line.rstrip('\r\n').split('\t')
        try:
            x,y=[float(row[k].replace(',','.')) for k in (0,channel)]
            if not isfinite(x) or not isfinite(y) or points and x<points[-1][0]:raise ValueError()
        except (IndexError,ValueError):
            raise ValueError(f'Проверьте время и показание в строке {i}.')
        if len(points)>=100000:raise ValueError('Более 100 000 точек в канале.')
        points.append([x,y,i])
    if not points:raise ValueError('Нет измерений.')
    return {'channels':labels,'axes':['Время, мин',units[channel],None,None],
            'curves':[dict(points=points,axis='left',mode='line',label=labels[channel])]}

@router.get('/api/stage-files/{key}/channels')
def channels(key:int,channel:int=1):
    name,data=original(key)
    if not name.lower().endswith('.txt'):raise HTTPException(422,'Выберите TXT.')
    try:return telemetry(data,channel)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
