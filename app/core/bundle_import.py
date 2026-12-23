"""Validated, explicitly synthetic multi-section package upload.

Input bytes are retained and passed to the established imports, not replaced by
a regenerated demo. An arbitrary set of PDFs cannot be classified safely;
only the shipped complete demonstration packages qualify for auto-routing.
"""
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile, BadZipFile
from fastapi import APIRouter, File, HTTPException, UploadFile
from sqlalchemy import select
from openpyxl import load_workbook
from . import stage_templates as st, workflow as wf, schema as s, extended_demo as ex
from .db import engine

router=APIRouter()
FILE_LIMIT=2*1024*1024
PACK_LIMIT=20*1024*1024
MAX_FILES=120
IGNORED={'manifest.json','README.txt','.DS_Store'}

def basename(name):
    return PurePosixPath(name.replace(chr(92),'/')).name

def read_package(files):
    if not files or len(files)>MAX_FILES:raise ValueError('Выберите один ZIP или полный комплект файлов.')
    result={}
    def add(name,data):
        key=basename(name)
        if key in IGNORED:return
        if key in result:raise ValueError('Повторяющееся имя файла: '+key)
        if len(data)>FILE_LIMIT:raise ValueError('Слишком большой файл тестового комплекта: '+key)
        result[key]=data
    try:
        if len(files)==1 and basename(files[0].filename or '').lower().endswith('.zip'):
            raw=files[0].file.read(PACK_LIMIT+1)
            if len(raw)>PACK_LIMIT:raise ValueError('Слишком большой ZIP.')
            with ZipFile(BytesIO(raw)) as z:
                entries=[x for x in z.infolist() if not x.is_dir()]
                if len(entries)>MAX_FILES or sum(x.file_size for x in entries)>PACK_LIMIT:
                    raise ValueError('Превышен размер или количество файлов тестового архива.')
                # Never extract paths. Refuse encrypted files, duplicate names and unknown entries.
                for ent in entries:
                    if ent.flag_bits&1:raise ValueError('Защищённые ZIP-файлы не поддерживаются.')
                    if basename(ent.filename) in IGNORED:continue
                    if ent.file_size>FILE_LIMIT:raise ValueError('Слишком большой файл тестового комплекта.')
                    with z.open(ent) as inp:add(ent.filename,inp.read(FILE_LIMIT+1))
        else:
            for file in files:
                name=basename(file.filename or '')
                if name.lower().endswith('.zip'):raise ValueError('Загружайте ZIP отдельно или выберите все распакованные файлы.')
                if name in IGNORED:continue
                add(name,file.file.read(FILE_LIMIT+1))
                if sum(map(len,result.values()))>PACK_LIMIT:raise ValueError('Превышен суммарный размер комплекта.')
    except (BadZipFile,RuntimeError,NotImplementedError) as e:
        raise ValueError('Не удалось прочитать ZIP тестового комплекта.') from e
    finally:
        for file in files:file.file.close()
    return result

def same_workbook(actual,reference):
    # Excel/ZIP metadata (including save timestamp) may differ. Compare every
    # cell and sheet without using untrusted comments, formulas or manifests as routing.
    st.check_zip(actual)
    with ZipFile(BytesIO(actual)) as z:
        if sum(x.file_size for x in z.infolist())>PACK_LIMIT:return False
        if any('externalLink' in x.filename or 'vbaProject' in x.filename or 'embeddings/' in x.filename for x in z.infolist()):return False
    a=load_workbook(BytesIO(actual),read_only=True,data_only=False,keep_links=False)
    b=load_workbook(BytesIO(reference),read_only=True,data_only=False,keep_links=False)
    try:
        if a.sheetnames!=b.sheetnames:return False
        for name in b.sheetnames:
            x,y=a[name],b[name]
            if x.max_row!=y.max_row or x.max_column!=y.max_column:return False
            if list(x.values)!=list(y.values):return False
        return True
    finally:a.close();b.close()

def validate_package(files):
    data=read_package(files)
    edition=ex.NEW if 'demo_0720_water_history.xlsx' in data else ex.EDITION
    if f'demo_{edition}_water_history.xlsx' in data:
        refs=ex.sources_with_common(edition) if edition==ex.NEW or any(name in data for name in ('demo_operation_program_general.pdf','demo_operation_acceptance_general.pdf')) else ex.sources()
        expected={x['filename'] for x in refs}
        if set(data)!=expected:
            raise ValueError('Отсутствуют: '+', '.join(sorted(expected-set(data)))+'; неизвестные: '+', '.join(sorted(set(data)-expected)))
        for src in refs:
            name=src['filename'];actual=data[name]
            try:matched=same_workbook(actual,src['data']) if name.endswith('.xlsx') else actual==src['data']
            except Exception as e:raise ValueError(name+': не удалось проверить файл.') from e
            if not matched:raise ValueError(name+': отличается от исходного синтетического комплекта.')
            src['data']=actual
        return edition,refs
    sources=st.demo_sources()
    expected={x['filename'] for x in sources}
    if set(data)!=expected:
        missing=sorted(expected-set(data));other=sorted(set(data)-expected)
        terms=[]
        if missing:terms.append('Отсутствуют: '+', '.join(missing))
        if other:terms.append('Неизвестные: '+', '.join(other))
        raise ValueError('Нужны все 46 файлов неизменённого ДЕМО-комплекта. '+'. '.join(terms))
    # Identify edition by the passport-bearing report, not file names or manifest.
    editions=[]
    for edition in st.DEMO_EDITIONS:
        ref=sources if edition==st.DEMO_EDITION else st.demo_sources(edition)
        report=next(x for x in ref if x['filename']=='report.xlsx')
        try:matched=same_workbook(data['report.xlsx'],report['data'])
        except Exception as e:raise ValueError('report.xlsx: не удалось проверить синтетический образец.') from e
        if matched:editions.append((edition,ref));break
    if not editions:raise ValueError('Не распознан неизменённый лабораторный отчёт ДЕМО 0.7.5 или 0.7.6.')
    edition,sources=editions[0]
    for src in sources:
        name=src['filename'];actual=data[name]
        try:matched=same_workbook(actual,src['data']) if name.endswith('.xlsx') else actual==src['data']
        except Exception as e:raise ValueError(name+': не удалось проверить файл.') from e
        if not matched:raise ValueError(name+': отличается от исходного синтетического комплекта. Для изменённых или рабочих файлов выберите конкретный раздел импорта.')
        src['data']=actual
    return edition,sources

def destination(src):
    if src['kind']=='water':return 'История исследований источников воды'
    if src.get('purpose')=='journal' or src['filename']=='journal.xlsx':return 'Журнал лабораторных испытаний'
    if src['kind'] in ('lab','lab_pdf'):return 'Стационарные лабораторные исследования'+(' · '+src['report_date'] if src.get('report_date') else '')
    label=st.SECTIONS[src['section']][0]
    leaf=src['leaf']
    return ('Общие документы операции · ' if src.get('stage')==0 else '')+label+(' / '+leaf if leaf else '')

def prepared(files):
    try:return validate_package(files)
    except ValueError as e:raise HTTPException(422,str(e)) from e

@router.post('/api/workflow/bundle/check')
def check_bundle(files:list[UploadFile]=File(...)):
    edition,sources=prepared(files)
    ctx=ex.context(edition) if edition in (ex.EDITION,ex.NEW) else st.demo_context(edition)
    with engine().connect() as conn:
        exists=bool(conn.scalar(select(s.organization.c.id).where(s.organization.c.name==ctx['organization'])))
    return {'edition':edition,'well':ctx['well'],'total':len(sources),'existing':exists,
            'items':[{'filename':src['filename'],'destination':destination(src)} for src in sources]}

@router.post('/api/workflow/bundle/load')
def load_bundle(files:list[UploadFile]=File(...)):
    edition,sources=prepared(files)
    if edition in (ex.EDITION,ex.NEW):return wf.load_extended_demo(sources,edition)
    return wf.load_demo_sources(sources,st.demo_context(edition),'DEMO-LAB-'+edition)
