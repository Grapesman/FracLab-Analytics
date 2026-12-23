"""Explicit scoped deletion; unreferenced RAW copies are removed, audit retained."""
from hashlib import sha256
import json
from sqlalchemy import select, delete, update, insert, text
from . import schema as s, db_management as dm
from .db import engine
from .original_cleanup import purge_documents, result_with_cleanup

# All mutable working tables are locked in the same order as full reset.
# This prevents concurrent modifications between rechecking the plan and executing it.
DELETE_ORDER=(s.operation_dataset,s.stage_file,s.water_registry_file,s.frac_stage,s.job_assignment,s.issue,s.candidate,s.import_job,s.recipe_component,s.recipe,
              s.rheology_fit,s.measurement,s.experiment,s.lab_result,s.water_sample,s.journal_test,
              s.lab_report,s.frac_operation,s.well,s.field,s.organization)
LABELS={s.operation_dataset:'Структурированные данные этапов (STAGING)',s.water_registry_file:'Реестры проб воды',s.frac_stage:'Стадии ГРП',s.stage_file:'Документы этапов ГРП',s.organization:'Дочерние общества',s.field:'Месторождения',s.well:'Скважины',
        s.frac_operation:'Операции ГРП',s.lab_report:'Лабораторные отчёты',s.import_job:'Загрузки Excel',
        s.journal_test:'Записи лабораторных журналов',s.experiment:'Испытания',s.measurement:'Измерения',
        s.rheology_fit:'Аппроксимации',s.lab_result:'Лабораторные показатели',s.water_sample:'Пробы воды',
        s.recipe:'Рецептуры',s.recipe_component:'Компоненты рецептур',s.job_assignment:'Привязки загрузок',
        s.issue:'Замечания',s.candidate:'Распознанные записи'}

def batches(values,size=5000):
    for i in range(0,len(values),size):yield values[i:i+size]

def plan(c,kind,id_):
    if kind not in dm.KINDS:raise ValueError('Неизвестный тип записи.')
    t=dm.KINDS[kind]
    def read(table,condition):
        return [dict(r) for r in c.execute(select(table).where(condition).order_by(table.c[list(table.primary_key.columns)[0].name])).mappings()]
    root=read(t,t.c.id==id_)
    if not root:raise ValueError('Запись не найдена.')
    root=root[0]; rows={x:[] for x in DELETE_ORDER};rows[t]=[root]
    def ids(table):return [r[list(table.primary_key.columns)[0].name] for r in rows[table]]
    def children(table,col,values):
        if values:
            rows[table]=sorted((r for batch in batches(values) for r in read(table,col.in_(batch))),key=lambda r:r[list(table.primary_key.columns)[0].name])
    if kind=='organization':children(s.field,s.field.c.organization_id,ids(s.organization))
    if kind in ('organization','field'):children(s.well,s.well.c.field_id,ids(s.field))
    if kind in ('organization','field','well'):
        children(s.frac_operation,s.frac_operation.c.well_id,ids(s.well))
        children(s.lab_report,s.lab_report.c.well_id,ids(s.well))
        children(s.journal_test,s.journal_test.c.well_id,ids(s.well))
        children(s.water_registry_file,s.water_registry_file.c.well_id,ids(s.well))
    reports=ids(s.lab_report); wells=ids(s.well)
    children(s.stage_file,s.stage_file.c.operation_id,ids(s.frac_operation))
    children(s.frac_stage,s.frac_stage.c.operation_id,ids(s.frac_operation))
    children(s.operation_dataset,s.operation_dataset.c.stage_file_id,ids(s.stage_file))
    children(s.experiment,s.experiment.c.report_id,reports)
    children(s.water_sample,s.water_sample.c.report_id,reports)
    # Include any cross-reference, then reject it if it belongs to another report.
    from sqlalchemy import or_
    if reports:
        rows[s.lab_result]=read(s.lab_result,or_(s.lab_result.c.report_id.in_(reports),s.lab_result.c.water_sample_id.in_(ids(s.water_sample))))
        rows[s.recipe]=read(s.recipe,or_(s.recipe.c.report_id.in_(reports),s.recipe.c.experiment_id.in_(ids(s.experiment))))
        if any(r['report_id'] not in reports for r in rows[s.lab_result]+rows[s.recipe]):
            raise ValueError('Есть ссылки из другого отчёта. Сначала устраните их.')
    children(s.recipe_component,s.recipe_component.c.recipe_id,ids(s.recipe))
    for table in (s.measurement,s.rheology_fit):children(table,table.c.experiment_id,ids(s.experiment))
    children(s.job_assignment,s.job_assignment.c.report_id,reports)
    if kind=='upload':children(s.job_assignment,s.job_assignment.c.job_id,[id_])
    else:children(s.import_job,s.import_job.c.id,ids(s.job_assignment))
    jobs=ids(s.import_job)
    for table in (s.issue,s.candidate):children(table,table.c.job_id,jobs)
    # Published jobs lack exact CORE-row provenance in this release. Do not silently destroy them.
    if any(r['status']=='published' for r in rows[s.import_job]):
        raise ValueError('Есть опубликованные инженерные загрузки. Их безопасное выборочное удаление пока недоступно.')
    raw_links=read(s.document_upload,s.document_upload.c.well_id.in_(wells)) if wells else []
    detach_reports=read(s.lab_report,s.lab_report.c.operation_id==id_) if kind=='operation' else []
    name=root.get('display_name') or root.get(dm.LABELS.get(kind,'name'))
    if kind=='upload':name=c.execute(select(s.document_upload.c.original_name).where(s.document_upload.c.id==root['upload_id'])).scalar_one()
    groups=[{'label':LABELS[x],'count':len(rows[x])} for x in DELETE_ORDER if rows[x]]
    pdfs=sum(r['document_id'] is not None for r in rows[s.lab_report])
    if pdfs:groups.append({'label':'Прикреплённые PDF (отвязка)','count':pdfs})
    if detach_reports:groups.append({'label':'Отчёты (отвязка от операции, без удаления)','count':len(detach_reports)})
    if raw_links:groups.append({'label':'Исходные загрузки (отвязка от скважины)','count':len(raw_links)})
    # Include all selected values, not just counts: stale confirmation cannot delete a changed branch.
    fingerprint={'kind':kind,'id':id_,'rows':{x.fullname:rows[x] for x in DELETE_ORDER},'raw':raw_links,'detach_reports':detach_reports}
    token=sha256(json.dumps(fingerprint,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    return {'name':str(name),'groups':groups,'token':token,'kind':kind,'id':id_}, rows, raw_links, detach_reports

def preview(kind,id_):
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        return plan(c,kind,id_)[0]

def execute(c,kind,id_,token):
    public,rows,raw_links,detach_reports=plan(c,kind,id_)
    if public['token']!=token:raise ValueError('Состав записей изменился. Откройте подтверждение заново.')
    # Capture original IDs before deleting their owners.
    doc_ids={r['document_id'] for t in (s.stage_file,s.water_registry_file,s.lab_report,s.experiment,s.journal_test) for r in rows[t] if r.get('document_id') is not None}
    doc_ids.update(r['document_id'] for r in raw_links)
    upload_ids={r['upload_id'] for r in rows[s.import_job]}
    for batch in batches(sorted(upload_ids)):
        doc_ids.update(c.execute(select(s.document_upload.c.document_id).where(s.document_upload.c.id.in_(batch))).scalars())
    source_ids={r['source_id'] for t in (s.issue,s.candidate,s.rheology_fit,s.lab_result,s.recipe_component) for r in rows[t] if r.get('source_id') is not None}
    for batch in batches(sorted(source_ids)):
        doc_ids.update(c.execute(select(s.source_reference.c.document_id).where(s.source_reference.c.id.in_(batch))).scalars())
    for batch in batches([r['id'] for r in raw_links]):
        c.execute(update(s.document_upload).where(s.document_upload.c.id.in_(batch)).values(well_id=None))
    for batch in batches([r['id'] for r in detach_reports]):
        c.execute(update(s.lab_report).where(s.lab_report.c.id.in_(batch)).values(operation_id=None))
    for t in DELETE_ORDER:
        if not rows[t]:continue
        pk=list(t.primary_key.columns)[0]
        for batch in batches([r[pk.name] for r in rows[t]]):
            if c.execute(delete(t).where(pk.in_(batch))).rowcount!=len(batch):
                raise ValueError('Состав записей изменился.')
    # Remove the selected import's unused upload row even if another upload
    # still references identical bytes. A surviving job or well link protects it.
    for batch in batches(sorted(upload_ids)):
        u=s.document_upload
        c.execute(delete(u).where(u.c.id.in_(batch),u.c.well_id.is_(None),~select(s.import_job.c.id).where(s.import_job.c.upload_id==u.c.id).exists()))
    keys=purge_documents(c,doc_ids)
    c.execute(insert(s.event).values(actor='local_user',action='delete_scoped',entity=kind,entity_id=id_,details={'name':public['name'],'groups':public['groups'],'removed_original_keys':keys,'ids':{t.fullname:[r[list(t.primary_key.columns)[0].name] for r in rows[t]] for t in DELETE_ORDER if rows[t]}}))
    return {'ok':True,'_purge_keys':keys}

def remove(kind,id_,token):
    with engine().begin() as c:
        c.execute(text('LOCK TABLE '+dm.TABLE_NAMES+' IN SHARE ROW EXCLUSIVE MODE'))
        result=execute(c,kind,id_,token)
    keys=result.pop('_purge_keys')
    return result_with_cleanup(result,keys,get_engine=engine)
