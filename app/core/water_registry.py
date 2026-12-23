"""Water source registry: original multi-year format, source-specific ranges and validation."""
from hashlib import sha256
from pathlib import Path
from io import BytesIO
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import quote
from zipfile import ZipFile
from collections import Counter
import re
import os
from fastapi import APIRouter, UploadFile, HTTPException
from fastapi.responses import Response
from openpyxl import load_workbook
from sqlalchemy import select, insert
from sqlalchemy.dialects.postgresql import insert as pg_insert
from . import schema as s
from .db import engine
from app.imports.reader import detect_format
from app.imports.store import save_original

router=APIRouter()
f=s.water_registry_file
d=s.document
HEADERS=['№ пробы','Заказчик','Дата отбора','Месторождение','Источник','Удельная плотность, г/мл','Температура, °C','pH','Общая минерализация (TDS), мг/л','Общая жесткость, мг/л','Бикарбонаты, мг/л','Хлориды, мг/л','Железо, мг/л','Сульфаты, мг/л','Выполнил','Комментарии']
MEASURES=HEADERS[5:14]
REQUIRED=HEADERS[:14]
MAX_BYTES=40*1024*1024
NUMBER=r'[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)'
MISSING={'','-','—','–','н/д','нет данных','н.д.'}

def norm(x):return ' '.join(str(x if x is not None else '').replace('ё','е').replace('Ё','Е').lower().split())
def display(x):
    return x.isoformat()[:10] if isinstance(x,(date,datetime)) else str(x) if x is not None else ''
def number(x):return Decimal(x.replace(',','.'))

def interval(value,criterion=False,parameter=''):
    """Only explicit values/limits; never impute a value at a detection limit."""
    v=norm(value).replace('≤','<=').replace('≥','>=').replace('−','-')
    if criterion:
        unit='°c' if parameter=='Температура, °C' else 'мг/л' if 'мг/л' in parameter else 'г/мл' if 'г/мл' in parameter else ''
        if unit:v=re.sub(r'\s*'+re.escape(unit)+r'\s*$','',v)
        v=re.sub(r'^менее\s+','<',v);v=re.sub(r'^более\s+','>',v)
        v=re.sub(r'^не более\s+','<=',v);v=re.sub(r'^не менее\s+','>=',v)
        m=re.fullmatch(r'('+NUMBER+r')\s*[-–—]\s*('+NUMBER+r')',v)
        if m:
            a,b=map(number,m.groups())
            return (a,True,b,True) if a<=b else None
    m=re.fullmatch(r'(<=|>=|<|>|=)?\s*('+NUMBER+r')',v)
    if not m:return None
    op,val=m.group(1) or '=',number(m.group(2))
    if op=='=':return val,True,val,True
    if op in ('<','<='):return None,False,val,op=='<='
    return val,op=='>=',None,False

def compare_interval(observed,allowed):
    lo,li,hi,ui=observed; a,ai,b,bi=allowed
    # Disjoint intervals prove an exceedance; partial overlap is inconclusive.
    if hi is not None and a is not None and (hi<a or hi==a and not(ui and ai)):return 'outside'
    if lo is not None and b is not None and (lo>b or lo==b and not(li and bi)):return 'outside'
    lower_ok=a is None or lo is not None and (lo>a or lo==a and (ai or not li))
    upper_ok=b is None or hi is not None and (hi<b or hi==b and (bi or not ui))
    return 'within' if lower_ok and upper_ok else 'uncertain'

def date_ok(x):
    if isinstance(x,(date,datetime)):return True
    for fmt in ('%Y-%m-%d','%d.%m.%Y','%d/%m/%Y'):
        try:datetime.strptime(str(x).strip(),fmt);return True
        except ValueError:pass
    return False

def inspect(payload):
    if not payload or len(payload)>MAX_BYTES:raise ValueError('Лимит 40 МиБ.')
    if detect_format(payload) not in ('xlsx','xlsm'):raise ValueError('Ожидается XLSX или XLSM с реестром проб воды.')
    with ZipFile(BytesIO(payload)) as z:
        if sum(x.file_size for x in z.infolist())>150*1024*1024 or len(z.infolist())>2048:raise ValueError('Слишком большой распакованный Excel.')
    w=load_workbook(BytesIO(payload),read_only=True,data_only=True,keep_links=False)
    rows=[];sheets=[];issues=[];evaluations=[];ignored=[];seen=set();recognized=False
    def issue(severity,sheet,row,parameter,message):
        issues.append(dict(severity=severity,sheet=sheet,row=row,parameter=parameter,message=message))
    try:
        for ws in w:
            if (ws.max_column or 0)>256 or (ws.max_row or 0)>20000:raise ValueError('Слишком большая таблица.')
            mapping=None;pre=[];meta=None
            for i,rec in enumerate(ws.iter_rows(values_only=True),1):
                if i>20000 or len(rec)>256:raise ValueError('Слишком большая таблица.')
                if mapping is None and i<=30:
                    values=[norm(x) for x in rec]
                    # Recognize by semantic column signature, not filename or sheet name.
                    if all(norm(h) in values for h in HEADERS[:5]) and sum(norm(h) in values for h in MEASURES)>=3:
                        recognized=True
                        mapping={h:values.index(norm(h)) for h in HEADERS if norm(h) in values}
                        for h in REQUIRED:
                            if h not in mapping:issue('error',ws.title,i,h,'Отсутствует обязательный заголовок.')
                        for h in HEADERS:
                            if values.count(norm(h))>1:issue('error',ws.title,i,h,'Повторяющийся заголовок.')
                        ranges={}
                        # In the native layout a title occupies row 1 and criteria row 2.
                        # A one-row header legacy file has no source ranges.
                        if len(pre)>=2 and any('допустим' in norm(v) and 'диапазон' in norm(v) for v in pre[-2]):
                            ranges={h:display(pre[-1][mapping[h]]) for h in MEASURES if h in mapping and mapping[h]<len(pre[-1]) and pre[-1][mapping[h]] is not None}
                        meta=dict(name=ws.title,header_row=i,count=0,ranges=ranges,notes=[])
                        # The new template offers a source-note cell above the executor/comments
                        # columns. The original workbook usually supplies a footer instead.
                        if len(pre)>=2 and 'Выполнил' in mapping:
                            j=mapping['Выполнил']
                            if j<len(pre[-2]) and j<len(pre[-1]) and 'источник критериев' in norm(pre[-2][j]):
                                note=display(pre[-1][j]).strip()
                                if note and not note.startswith('Оставьте диапазоны'):meta['notes'].append(note)
                        sheets.append(meta)
                        for h,v in ranges.items():
                            if norm(v) not in MISSING|{'не нормируется'} and interval(v,True,h) is None:
                                issue('warning',ws.title,i-1,h,'Диапазон сохранён как текст; автоматическое сравнение недоступно.')
                        continue
                    pre.append(rec);continue
                if mapping is None:break
                fields={h:rec[j] if j<len(rec) else None for h,j in mapping.items()}
                if not any(v is not None and str(v).strip() for v in fields.values()):continue
                nonempty=[h for h,v in fields.items() if v is not None and str(v).strip()]
                if len(nonempty)==1 and nonempty[0]==HEADERS[0] and str(fields[HEADERS[0]]).lstrip().startswith('*'):
                    meta['notes'].append(display(fields[HEADERS[0]]));continue
                if all(norm(fields.get(h))==norm(h) for h in HEADERS[:5]):continue
                if len(rows)>=10000:raise ValueError('Не более 10 000 проб в одном импорте.')
                raw={h:display(fields.get(h)) for h in HEADERS}
                missing=[h for h in HEADERS[:5] if not raw[h].strip()]
                if missing:
                    issue('error',ws.title,i,', '.join(missing),'Неполные реквизиты пробы; строка не будет загружена.');continue
                if not date_ok(fields.get(HEADERS[2])):issue('error',ws.title,i,HEADERS[2],'Не распознана дата отбора.')
                row_key=tuple(norm(raw[h]) for h in HEADERS[:2])
                if row_key in seen:issue('warning',ws.title,i,HEADERS[0],'Повтор номера пробы у того же заказчика; записи не объединены автоматически.')
                seen.add(row_key)
                for h in MEASURES:
                    if norm(raw[h]) in MISSING:
                        issue('warning',ws.title,i,h,'Результат отсутствует; не заменён нулём.');continue
                    obs=interval(raw[h])
                    if obs is None:
                        issue('warning',ws.title,i,h,'Нет однозначного числового результата; исходный текст сохранён.');continue
                    val=meta['ranges'].get(h,'')
                    allowed=interval(val,True,h)
                    if allowed is not None:
                        status=compare_interval(obs,allowed)
                        if status!='within':evaluations.append(dict(sheet=ws.title,row=i,parameter=h,value=raw[h],criterion=val,status=status))
                rows.append(raw|{'Лист':ws.title,'Строка':i});meta['count']+=1
            if mapping is None:ignored.append(ws.title)
    finally:w.close()
    if recognized and not rows:issue('error',None,None,None,'Не найдены строки с реквизитами проб.')
    stats=Counter(x['severity'] for x in issues)
    states=Counter(x['status'] for x in evaluations)
    return dict(recognized=recognized,count=len(rows),sheets=sheets,ignored_sheets=ignored,
        errors=stats['error'],warnings=stats['warning'],issues=issues,range_checks=evaluations,
        outside=states['outside'],uncertain=states['uncertain'],rows=rows)

def parse(payload):
    result=inspect(payload)
    if not result['recognized']:raise ValueError('Не найдены заголовки реестра проб воды.')
    if result['errors']:raise ValueError('Реестр содержит ошибки: '+result['issues'][0]['message'])
    return result['rows']

def check_file(file):
    payload=file.file.read(MAX_BYTES+1)
    try:return payload,inspect(payload)
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    except Exception as exc:raise HTTPException(422,'Не удалось прочитать реестр Excel.') from exc
    finally:file.file.close()

def public_analysis(result):return {k:v for k,v in result.items() if k!='rows'}

@router.post('/api/water-history/check')
def check(file:UploadFile):
    _,result=check_file(file)
    return public_analysis(result)|{'preview':result['rows'][:3], 'locations':sorted({(r['Заказчик'],r['Месторождение']) for r in result['rows']})}

@router.get('/api/water-history/template')
def template():
    return template_file('water_history_template.xlsx')

@router.get('/api/water-history/example')
def example():
    return template_file('water_history_demo.xlsx')

def template_file(name):
    p=Path(__file__).parents[1]/'reference'/name
    return Response(p.read_bytes(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="{name}"'})

def require_well(c,well_id):
    if well_id is not None and not c.scalar(select(s.well.c.id).where(s.well.c.id==well_id)):
        raise HTTPException(404,'Скважина не найдена.')

@router.get('/api/water-history')
def listing(well_id:int|None=None):
    query=select(f).order_by(f.c.id.desc())
    with engine().connect() as c:
        require_well(c,well_id)
        if well_id is not None:query=query.where(f.c.well_id==well_id)
        files=[dict(row) for row in c.execute(query).mappings()]
        from . import document_review
        reviews=document_review.states(c,'water_registry_file',[row['id'] for row in files])
        for row in files:row['content_review']=document_review.current(reviews.get(row['id']),row['document_id'])
        return {'files':files}

@router.put('/api/water-history/{key}/well')
def bind_legacy(key:int,well_id:int):
    with engine().begin() as c:
        require_well(c,well_id)
        row=c.execute(select(f).where(f.c.id==key).with_for_update()).mappings().one_or_none()
        if not row:raise HTTPException(404,'Реестр не найден.')
        if row['well_id']==well_id:return {'ok':True,'id':key}
        if row['well_id'] is not None:raise HTTPException(409,'Реестр уже привязан к другой скважине.')
        if c.scalar(select(f.c.id).where(f.c.document_id==row['document_id'],f.c.well_id==well_id)):
            raise HTTPException(409,'Этот оригинал уже загружен для выбранной скважины. Старый реестр сохранён.')
        c.execute(f.update().where(f.c.id==key).values(well_id=well_id))
        c.execute(insert(s.event).values(actor='local_user',action='bind_water_registry',entity='water_registry_file',entity_id=key,details={'well_id':well_id}))
    return {'ok':True,'id':key}

@router.post('/api/water-history')
def upload(file:UploadFile,well_id:int|None=None):
    name=Path((file.filename or '').replace(chr(92),'/')).name
    payload,result=check_file(file)
    if not result['recognized']:raise HTTPException(422,'Не распознана структура реестра проб воды.')
    if result['errors']:raise HTTPException(422,'Реестр содержит ошибки. Сначала выполните проверку файла и исправьте замечания.')
    rows=result['rows'];fmt=detect_format(payload);analysis=public_analysis(result)
    digest=sha256(payload).hexdigest()
    with engine().begin() as c:
        require_well(c,well_id)
        c.execute(pg_insert(d).values(sha256=digest,storage_key=digest+'.'+fmt,format=fmt,byte_size=len(payload)).on_conflict_do_nothing())
        doc=c.execute(select(d).where(d.c.sha256==digest).with_for_update()).one()
        save_original(payload,digest,doc.format)
        old=c.execute(select(f.c.id,f.c.analysis,f.c.rows).where(f.c.document_id==doc.id,f.c.well_id==well_id)).one_or_none()
        if old is None and well_id is not None:
            # Explicitly selected destination: reuse a previously unassigned original.
            old=c.execute(select(f.c.id,f.c.analysis,f.c.rows).where(f.c.document_id==doc.id,f.c.well_id.is_(None)).with_for_update()).one_or_none()
            if old:
                c.execute(f.update().where(f.c.id==old.id).values(well_id=well_id))
                c.execute(insert(s.event).values(actor='local_user',action='bind_water_registry',entity='water_registry_file',entity_id=old.id,details={'well_id':well_id}))
        duplicate=old is not None
        if old is None:
            key=c.scalar(insert(f).values(document_id=doc.id,well_id=well_id,original_name=name[:500],rows=rows,analysis=analysis).returning(f.c.id))
            c.execute(insert(s.event).values(actor='local_user',action='import_water_registry',entity='water_registry_file',entity_id=key,details={'rows':len(rows),'name':name[:500],'warnings':result['warnings'],'well_id':well_id}))
        else:
            key=old.id
            if not old.analysis:
                if old.rows!=rows:raise HTTPException(409,'Ранее импортированные строки отличаются от результатов новой проверки. Старые данные не изменены; проверьте оригинал и прежнюю загрузку.')
                c.execute(f.update().where(f.c.id==key).values(analysis=analysis))
    return {'duplicate':duplicate,'id':key,'well_id':well_id,'count':len(rows),'warnings':result['warnings'],'outside':result['outside'],'uncertain':result['uncertain']}

@router.get('/api/water-history/{key}/original')
def download(key:int):
    with engine().connect() as c:
        row=c.execute(select(f.c.original_name,d.c.storage_key,d.c.sha256,d.c.format).join_from(f,d).where(f.c.id==key)).one_or_none()
    if not row or row.storage_key!=row.sha256+'.'+row.format or row.format not in ('xlsx','xlsm'):raise HTTPException(404,'Документ недоступен.')
    try:payload=(Path(os.getenv('ORIGINALS_DIR','originals'))/row.storage_key).read_bytes()
    except OSError:raise HTTPException(404,'Нет оригинала в хранилище.')
    if sha256(payload).hexdigest()!=row.sha256:raise HTTPException(409,'Нарушена целостность оригинала.')
    return Response(payload,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(row.original_name,safe='')})
