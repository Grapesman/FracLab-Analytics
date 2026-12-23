"""One catalogue of the existing import forms, independent of stored data.

The older seven-workbook API is kept intact for compatibility. No new
engineering schema or data are generated here; existing generators are reused.
"""
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from fastapi import APIRouter, HTTPException, Query
from . import stage_templates as st, water_registry as wr, workflow as wf
from .db import engine
from app.imports import templates as lab

router=APIRouter()
# Group names follow the well tree; group archives contain the union of their
# sub-sections. A sheet shared by several branches is downloaded only once.
OP_GROUPS={
    'preparation':('equipment','quality'),
    'diagnostics':('injection','mini','redesign'),
    'reporting':('field','acceptance','post_control','final'),
}
LAB_KEYS=tuple(k for k in lab.SPECS if k!='journal')
WATER_ID='water-history'
OP_RULES=('Один Excel на этап и стадию. Заполните паспорт по объекту: ДО, месторождение, скважина, куст, '
          'операция и номер стадии (0 — общие документы). Укажите тип данных: РАБОЧИЕ или СИНТЕТИЧЕСКИЕ '
          '(только ДЕМО). Дату измерений / версии укажите для сравнения по датам (необязательно). Сохраните имена листов, заголовки и единицы. Введите фактические данные; '
          'ненужные листы оставьте пустыми, но не удаляйте. Для PDF/TXT загрузите оригиналы отдельно.')

def catalog_rows():
    water={'id':WATER_ID,'filename':'water_history_template.xlsx','label':'История исследований источников воды',
           'section':'История исследований источников воды','kind':'water',
           'instructions':'Выберите скважину в окне импорта; весь реестр будет привязан к этой скважине. Одна строка — одна проба. Сохраните 16 заголовков и единицы. Обязательные поля записи: номер пробы, заказчик, дата отбора, месторождение и источник. Укажите критерии только при наличии подтверждённого источника. Пропуски не заменяйте нулями.',
           'sheets':[{'name':'Реестр проб воды (листы по годам)','columns':[{'header':h,'required':h in wr.HEADERS[:5],'type':'date' if i==2 else 'text' if i<5 or i>=14 else 'water'} for i,h in enumerate(wr.HEADERS)]}],
           'keywords':['вода','реестр','источник','проба','измерения']}
    lab_rows={r['id']:{**r,'kind':'lab','keywords':[r['section']]} for r in lab.catalog()}
    op_rows=[]
    for section,(label,filename,sheets) in st.SECTIONS.items():
        sheet_meta={x['key']:x['label'] for x in st.hierarchy()[section]}
        op_rows.append({'id':'op-'+section,'filename':filename,'label':label,'section':label,'kind':'operation','operation_section':section,
          'instructions':OP_RULES,'keywords':list(sheet_meta.values()),
          'sheets':[{'name':'Паспорт','columns':[{'header':label,'required':key!='pad','type':'number' if key=='stage' else 'text'} for label,key in st.META_FIELDS]+[{'header':'Тип данных','required':True,'type':'text'},{'header':'Дата измерений / версии','required':False,'type':'date'}]}]+
                  [{'name':name,'label':sheet_meta[name],'columns':[{'header':h,'type':typ,'required':req} for h,typ,req in cols]} for name,cols in sheets.items()]})
    return [water,op_rows[0],*(lab_rows[k] for k in LAB_KEYS),*op_rows[1:],lab_rows['journal']]

def group_rows(group='all'):
    rows=catalog_rows()
    if group=='all':return rows
    if group=='water':return [r for r in rows if r['id']==WATER_ID]
    if group=='journal':return [r for r in rows if r['id']=='journal']
    if group in ('report','recipes'):return [r for r in rows if r['id'] in LAB_KEYS]
    if group=='operation':return [r for r in rows if r['kind']=='operation']
    if group.startswith('op:'):
        key=group[3:]
        keys=OP_GROUPS.get(key,(key,))
        if all(k in st.SECTIONS for k in keys):
            return [r for r in rows if r.get('operation_section') in keys]
    raise HTTPException(422,'Неизвестный раздел каталога.')

def passport(well,operation,stage):
    if well is None and operation is None and stage is None:return {}
    if well is None or operation is None or stage is None or not 0<=stage<=9999:
        raise HTTPException(422,'Выберите скважину, операцию и стадию.')
    with engine().connect() as conn:return wf.context(conn,well,operation,stage)

def workbook(row,ctx):
    if row['id']==WATER_ID:
        return row['filename'],(Path(__file__).parents[1]/'reference'/row['filename']).read_bytes()
    if row['kind']=='operation':
        return st.book(row['operation_section'],ctx,False)
    return lab.workbook(row['id'])

@router.get('/api/template-library')
def list_templates(group:str='all'):
    return group_rows(group)

@router.get('/api/template-library/archive')
def archive_templates(group:str='all',well:int|None=None,operation:int|None=None,stage:int|None=None):
    rows=group_rows(group)
    ctx=passport(well,operation,stage) if any(r['kind']=='operation' for r in rows) else {}
    output=BytesIO()
    with ZipFile(output,'w',ZIP_DEFLATED) as z:
        for row in rows:
            name,payload=workbook(row,ctx);z.writestr(name,payload)
    name='GRP_templates.zip' if group=='all' else 'GRP_templates_'+group.replace(':','_')+'.zip'
    return wf.response_file(name,output.getvalue(),'application/zip')

@router.get('/api/template-library/file/{key}')
def single_template(key:str,well:int|None=None,operation:int|None=None,stage:int|None=None):
    row=next((x for x in catalog_rows() if x['id']==key),None)
    if row is None:raise HTTPException(404,'Шаблон не найден.')
    ctx=passport(well,operation,stage) if row['kind']=='operation' else {}
    name,payload=workbook(row,ctx)
    return wf.response_file(name,payload,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@router.get('/api/template-library/instrument/{device}/{purpose}')
def instrument_template(device:str,purpose:str):
    try:
        name,payload=lab.instrument_workbook(device,purpose)
    except ValueError as exc:
        raise HTTPException(404,str(exc)) from exc
    return wf.response_file(name,payload,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
