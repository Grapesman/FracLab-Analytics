"""Hierarchy services; all writes and audit events share a transaction."""
from datetime import date
from math import isfinite
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy import select, insert, update, func, text
from . import schema as s
from .db import engine

TABLES={'organization':s.organization,'field':s.field,'well':s.well,'operation':s.frac_operation,'report':s.lab_report}
PARENTS={'field':('organization_id','organization'),'well':('field_id','field'),'operation':('well_id','well'),'report':('well_id','well')}
LABELS={'organization':'Дочернее общество','field':'Месторождение','well':'Скважина','operation':'Операция ГРП','report':'Лабораторный отчёт'}
CATEGORIES=[('water','Состав воды','water_sample'),('recipes','Рецептуры жидкостей','recipe'),('chem','Химические реагенты','recipe_component'),('hydration','Гидратация',None),('temperature','Вязкость от температуры',None),('sst','Устойчивость к сдвигу',None),('stability','Стабильность жидкости',None),('rcp','Испытания RCP',None),('experiments','Первичные измерения','experiment'),('pdf','Лабораторный отчёт PDF',None),('documents','Исходные документы',None)]


def clean(value, required=True):
    value=(value or '').strip()
    if required and not value: raise ValueError('Заполните обязательное поле.')
    if len(value)>250: raise ValueError('Максимум 250 символов.')
    return value or None


def create_object(kind, name, parent_id=None, pad=None, object_date=None):
    if kind not in TABLES: raise ValueError('Неизвестный тип объекта.')
    name=clean(name)
    t=TABLES[kind]
    key={'organization':'name','field':'name','well':'number','operation':'operation_key','report':'report_number'}[kind]
    values={key:name}
    if kind in PARENTS:
        if not parent_id: raise ValueError('Выберите родительский объект.')
        values[PARENTS[kind][0]]=parent_id
    elif parent_id is not None: raise ValueError('У общества нет родительского объекта.')
    if kind=='well': values['pad']=clean(pad,False)
    if kind in ('operation','report'):
        values['operation_date' if kind=='operation' else 'report_date']=object_date
    with engine().begin() as conn:
        id_=conn.execute(insert(t).values(**values).returning(t.c.id)).scalar_one()
        conn.execute(insert(s.event).values(actor='local_user',action='create',entity=kind,entity_id=id_,details={'name':name,'parent_id':parent_id}))
    return id_


def prepare_hierarchy(organization, field, well, pad=None, report_number=None, report_date=None,
                      formation_temp_c=None, operation_key=None, operation_date=None):
    """Normalize inputs before opening a write transaction. No inferred identifiers."""
    values = dict(organization=clean(organization), field=clean(field), well=clean(well),
                  pad=clean(pad, False), report_number=clean(report_number, False),
                  report_date=report_date, formation_temp_c=formation_temp_c,
                  operation_key=clean(operation_key, False), operation_date=operation_date)
    if not values['report_number'] and (report_date is not None or formation_temp_c is not None):
        raise ValueError('Укажите номер лабораторного отчёта либо оставьте его дату и температуру пустыми.')
    if not values['operation_key'] and operation_date is not None:
        raise ValueError('Укажите номер операции ГРП либо оставьте её дату пустой.')
    if formation_temp_c is not None and not isfinite(formation_temp_c):
        raise ValueError('Температура должна быть конечным числом.')
    return values


def _audit(conn, kind, id_, action, details):
    conn.execute(insert(s.event).values(actor='local_user',action=action,entity=kind,entity_id=id_,details=details))


def _json_value(value):
    return value.isoformat() if isinstance(value,date) else value


def _resolve(conn, kind, identity, optional=None):
    """Use database uniqueness, never merge by approximate matching or overwrite filled values."""
    t=TABLES[kind]
    optional={k:v for k,v in (optional or {}).items() if v is not None}
    stmt=pg_insert(t).values(**identity,**optional).on_conflict_do_nothing(index_elements=list(identity)).returning(t.c.id)
    id_=conn.execute(stmt).scalar_one_or_none()
    if id_ is not None:
        _audit(conn,kind,id_,'create',{k:_json_value(v) for k,v in {**identity,**optional}.items()})
        return {'id':id_,'status':'created'}
    row=conn.execute(select(t).where(*(t.c[k]==v for k,v in identity.items()))).mappings().one()
    id_=row['id']; changed=False
    for k,v in optional.items():
        # Only fill a previously empty field; the predicate also protects concurrent edits.
        if row[k] is None:
            updated=conn.execute(update(t).where(t.c.id==id_,t.c[k].is_(None)).values({k:v}).returning(t.c.id)).scalar_one_or_none()
            if updated is not None:
                _audit(conn,kind,id_,'fill_missing',{'field':k,'before':None,'after':_json_value(v)})
                changed=True
                continue
        actual=conn.execute(select(t.c[k]).where(t.c.id==id_)).scalar_one()
        if actual!=v:
            labels={'pad':'Куст','operation_date':'Дата операции','formation_temp_c':'Пластовая температура','operation_id':'Связь с операцией'}
            raise ValueError(f'{LABELS[kind]} уже существует. {labels.get(k,k)}: в базе «{actual}», введено «{v}». Изменения не сохранены. Проверьте данные.')
    return {'id':id_,'status':'updated' if changed else 'reused'}


def write_hierarchy(conn, values):
    """All steps use one caller-owned transaction, including audit entries."""
    result={}
    result['organization']=_resolve(conn,'organization',{'name':values['organization']})
    result['field']=_resolve(conn,'field',{'organization_id':result['organization']['id'],'name':values['field']})
    result['well']=_resolve(conn,'well',{'field_id':result['field']['id'],'number':values['well']},{'pad':values['pad']})
    well_id=result['well']['id']
    if values['operation_key']:
        result['operation']=_resolve(conn,'operation',{'well_id':well_id,'operation_key':values['operation_key']},{'operation_date':values['operation_date']})
    if values['report_number']:
        result['report']=_resolve(conn,'report',{'well_id':well_id,'report_number':values['report_number'],'report_date':values['report_date'],'revision_no':1},
                                  {'formation_temp_c':values['formation_temp_c'],'operation_id':result.get('operation',{}).get('id')})
    return result


def create_hierarchy(**kwargs):
    values=prepare_hierarchy(**kwargs)
    with engine().begin() as conn:
        return write_hierarchy(conn,values)


def create_chain(organization, field=None, well=None, report=None):
    """Resolve an uninterrupted path in one transaction. Explicit existing IDs never rename objects."""
    if (well is not None and field is None) or (report is not None and well is None):
        raise ValueError('Заполните все родительские объекты.')
    parts=[('organization',organization),('field',field),('well',well)]
    normalized=[]
    for kind, part in parts:
        if part is None:break
        existing=part.get('id'); name=clean(part.get('name'),False); pad=clean(part.get('pad'),False)
        if (existing is None)==(name is None) or (existing is not None and pad is not None):
            raise ValueError('Выберите существующий объект или введите новое название.')
        normalized.append((kind,existing,name,pad))
    if report is not None:
        number=clean(report['report_number']); day=report['report_date']; temp=report['formation_temp_c']
        if day is None or not isfinite(temp) or temp < -273.15:
            raise ValueError('Укажите корректные дату и температуру отчёта.')
    result={}
    with engine().begin() as conn:
        for kind,existing,name,pad in normalized:
            t=TABLES[kind]; parent=PARENTS.get(kind)
            identity={parent[0]:result[parent[1]]['id']} if parent else {}
            if existing is not None:
                stmt=select(t.c.id).where(t.c.id==existing,*(t.c[k]==v for k,v in identity.items())).with_for_update()
                if conn.execute(stmt).scalar_one_or_none() is None:
                    raise ValueError('Объект не найден в выбранной ветке. Обновите дерево.')
                result[kind]={'id':existing,'status':'reused'}
            else:
                identity['number' if kind=='well' else 'name']=name
                result[kind]=_resolve(conn,kind,identity,{'pad':pad} if kind=='well' else None)
        if report is not None:
            result['report']=_resolve(conn,'report',{'well_id':result['well']['id'],'report_number':number,'report_date':day,'revision_no':1},{'formation_temp_c':temp})
    return result


def create_report_for_well(well_id, report_number, report_date, formation_temp_c=89):
    """Use the selected well ID; no recreation or renaming of ancestors."""
    number=clean(report_number)
    if report_date is None or not isfinite(formation_temp_c) or formation_temp_c < -273.15:
        raise ValueError('Укажите корректные дату и температуру отчёта.')
    with engine().begin() as conn:
        if conn.execute(select(s.well.c.id).where(s.well.c.id==well_id)).scalar_one_or_none() is None:
            raise ValueError('Выбранная скважина не найдена. Обновите дерево.')
        return _resolve(conn,'report',{'well_id':well_id,'report_number':number,'report_date':report_date,'revision_no':1},{'formation_temp_c':formation_temp_c})


def link_report(report_id, operation_id):
    with engine().begin() as conn:
        old=conn.execute(select(s.lab_report.c.operation_id).where(s.lab_report.c.id==report_id).with_for_update()).first()
        if old is None: raise ValueError('Отчёт не найден.')
        if old[0]==operation_id: return
        conn.execute(update(s.lab_report).where(s.lab_report.c.id==report_id).values(operation_id=operation_id))
        conn.execute(insert(s.event).values(actor='local_user',action='link_operation',entity='report',entity_id=report_id,details={'before':old[0],'after':operation_id}))


def read_tree():
    with engine().connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        rows={k:[dict(r) for r in conn.execute(select(t).order_by(t.c.id)).mappings()] for k,t in TABLES.items()}
        water=s.water_registry_file
        a=water.c.analysis
        rows['water_registries']=[dict(r) for r in conn.execute(select(water.c.id,water.c.document_id,water.c.well_id,water.c.original_name,
            func.jsonb_array_length(water.c.rows).label('row_count'),a['recognized'].as_boolean().label('recognized'),
            a['errors'].as_integer().label('errors'),a['warnings'].as_integer().label('warnings'),
            a['outside'].as_integer().label('outside'),a['uncertain'].as_integer().label('uncertain'))).mappings()]
        from . import document_review
        water_reviews=document_review.states(conn,'water_registry_file',[r['id'] for r in rows['water_registries']])
        for r in rows['water_registries']:
            r['content_review']=document_review.current(water_reviews.get(r['id']),r['document_id'])
        # Only the last rejected attempt per exact stage/leaf is useful for the
        # empty/error marker. Do not send the full audit log to the tree.
        e=s.event;stage=e.c.details['stage'].astext;section=e.c.details['section'].astext;leaf=e.c.details['leaf'].astext
        rows['stage_failures']=[dict(r) for r in conn.execute(select(e.c.entity_id.label('operation_id'),stage.label('stage'),section.label('section'),leaf.label('leaf'))
            .where(e.c.action=='reject_operation_file',e.c.entity=='operation',e.c.entity_id.in_([r['id'] for r in rows['operation']]))
            .distinct(e.c.entity_id,stage,section,leaf).order_by(e.c.entity_id,stage,section,leaf,e.c.id.desc())).mappings()]
        rows['stages']=[dict(r) for r in conn.execute(select(s.frac_stage).order_by(s.frac_stage.c.number)).mappings()]
        rows['stage_files']=[dict(r) for r in conn.execute(select(s.stage_file,s.document.c.format.label('format'),s.operation_dataset.c.row_count.label('dataset_rows'),s.operation_dataset.c.synthetic.label('dataset_synthetic'),s.operation_dataset.c.summary.label('dataset_summary')).join(s.document,s.stage_file.c.document_id==s.document.c.id).outerjoin(s.operation_dataset,s.stage_file.c.id==s.operation_dataset.c.stage_file_id).order_by(s.stage_file.c.id.desc())).mappings()]
        stage_reviews=document_review.states(conn,'stage_file',[r['id'] for r in rows['stage_files']])
        for r in rows['stage_files']:
            r['content_review']=document_review.stage_state(stage_reviews.get(r['id']),r['document_id'],r['format'])
        counts={k:conn.execute(select(func.count()).select_from(t)).scalar_one() for k,t in {'journal':s.journal_test,'imports':s.import_job,'errors':s.issue,'measurements':s.measurement}.items()}
        from app.imports.review import section_states
        states=section_states(conn,[r['id'] for r in rows['report']])
        for r in rows['report']:r['sections']=states[r['id']]
    from .stage_templates import hierarchy
    return {'objects':rows,'counts':counts,'workflow_leaves':hierarchy()}


def check_health():
    with engine().connect() as conn:
        conn.execute(text('SELECT 1 FROM core.organization LIMIT 1'))
        conn.execute(text('SELECT 1 FROM analytics.well_overview LIMIT 1'))
    return True


def report_details(report_id, category):
    # Read only; category selectors are fixed, never interpolated into SQL.
    e=s.experiment; r=s.recipe; c=s.recipe_component
    queries={
        'water':select(s.water_sample).where(s.water_sample.c.report_id==report_id),
        'recipes':select(r).where(r.c.report_id==report_id),
        'chem':select(c).join(r,c.c.recipe_id==r.c.id).where(r.c.report_id==report_id),
        'experiments':select(e).where(e.c.report_id==report_id),
        'documents':select(s.document.c.id,s.document.c.format,s.document.c.byte_size).join(s.lab_report,s.lab_report.c.document_id==s.document.c.id).where(s.lab_report.c.id==report_id),
    }
    if category not in {x[0] for x in CATEGORIES}: raise ValueError('Неизвестный раздел.')
    if category not in queries: return {'rows':[],'note':'Специализированный импорт и графики появятся на следующих этапах.'}
    with engine().connect() as conn:
        rows=[dict(x) for x in conn.execute(queries[category].limit(200)).mappings()]
    return {'rows':rows,'note':'До 200 строк. Полноценный просмотр и импорт — в следующих версиях.'}


NOTE_FIELDS={('well','description'),('well','operations_description'),('operation','description')}
def save_note(kind,object_id,field,value):
    if (kind,field) not in NOTE_FIELDS or len(value)>20000:
        raise ValueError('Недопустимое поле или длина описания.')
    t=TABLES[kind]
    with engine().begin() as c:
        old=c.execute(select(t.c[field]).where(t.c.id==object_id).with_for_update()).first()
        if old is None:raise ValueError('Объект не найден.')
        if old[0]!=value:
            c.execute(update(t).where(t.c.id==object_id).values({field:value}))
            _audit(c,kind,object_id,'edit_note',{'field':field,'before':old[0],'after':value})
    return {'ok':True}


DISPLAY_KINDS={'organization','field','well','report','operation'}

def save_display_name(kind,object_id,value):
    """Change only the presentation label. Empty input restores canonical display."""
    if kind not in DISPLAY_KINDS:raise ValueError('Этот объект не поддерживает пользовательское название.')
    value=clean(value,False)
    t=TABLES[kind]
    with engine().begin() as c:
        row=c.execute(select(t.c.display_name).where(t.c.id==object_id).with_for_update()).first()
        if row is None:raise ValueError('Объект не найден.')
        if row[0]!=value:
            c.execute(update(t).where(t.c.id==object_id).values(display_name=value))
            _audit(c,kind,object_id,'edit_display_name',{'before':row[0],'after':value})
    return {'ok':True,'display_name':value}


def combined_well_description(description, operations_description):
    """Present legacy notes together, without changing either field on read."""
    main=description or ''
    operations=operations_description or ''
    return main + ('\n\n' if main else '') + 'Проведённые операции ГРП:\n' + operations if operations else main


def normalize_description_rows(rows):
    if not isinstance(rows,list) or len(rows)>100:
        raise ValueError('Допустимо не более 100 строк описания.')
    result=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'parameter','value','unit'}:
            raise ValueError('Некорректная строка описания.')
        if any(not isinstance(row[k],str) or len(row[k])>limit for k,limit in [('parameter',250),('value',2000),('unit',100)]):
            raise ValueError('Недопустимая длина или тип значения в таблице.')
        normalized={k:v.strip() for k,v in row.items()}
        if not any(normalized.values()):continue
        if not normalized['parameter']:raise ValueError('Укажите параметр в каждой заполненной строке.')
        result.append(normalized)
    return result


def save_well_description(well_id,description,rows,previous_description,previous_rows):
    if not isinstance(description,str) or len(description)>50000:
        raise ValueError('Описание не должно превышать 50 000 символов.')
    rows=normalize_description_rows(rows)
    t=s.well
    with engine().begin() as c:
        old=c.execute(select(t.c.description,t.c.operations_description,t.c.description_rows).where(t.c.id==well_id).with_for_update()).mappings().first()
        if old is None:raise ValueError('Скважина не найдена.')
        before=dict(old)
        if combined_well_description(old['description'],old['operations_description'])!=previous_description or old['description_rows']!=previous_rows:
            raise ValueError('Описание изменилось. Обновите страницу перед сохранением.')
        after={'description':description,'operations_description':None,'description_rows':rows}
        if before!=after:
            c.execute(update(t).where(t.c.id==well_id).values(**after))
            _audit(c,'well',well_id,'edit_description',{'before':before,'after':after})
    return {'ok':True,**after}
