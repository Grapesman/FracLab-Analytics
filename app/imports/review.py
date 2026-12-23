"""Confirmed routing only. The preview never treats unvalidated data as CORE."""
from sqlalchemy import select,insert,func
import re
from datetime import date
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.core.db import engine
from app.core import schema as s
from .purpose import PURPOSES,suggest,compatible

SPECIAL={'sst':'sst','stability':'stability','recipe':'stability','recipe_1_0':'stability','recipe_2_2':'stability','combined':'stability','rcp':'rcp','hydration':'hydration'}
TARGETS={'water':['water'],'recipes':['recipe'],'chem':['recipe'],'experiments':['grace_detail','grace_fit','brookfield','normalized_measurement','hydration_curve','temperature_curve'],'sst':['grace_detail','grace_fit','brookfield','normalized_measurement'],'stability':['grace_detail','grace_fit','brookfield','normalized_measurement'],'rcp':['grace_detail','grace_fit','brookfield','normalized_measurement'],'hydration':['grace_detail','grace_fit','brookfield','normalized_measurement','hydration_curve'],'temperature':['temperature_curve']}
def info(conn,job):
    j,u,a=s.import_job,s.document_upload,s.job_assignment
    row=conn.execute(select(j.c.id,j.c.template,j.c.status,u.c.original_name,a.c.report_id,a.c.purpose,a.c.confirmed).join(u,u.c.id==j.c.upload_id).outerjoin(a,a.c.job_id==j.c.id).where(j.c.id==job)).mappings().one_or_none()
    if not row:raise ValueError('Загрузка не найдена.')
    result=dict(row);result['suggested']=suggest(row['original_name'],row['template'])
    if row['template'] in ('report_modern','report_legacy'):
        t=s.candidate
        passport={}
        for p in conn.execute(select(t.c.value).where(t.c.job_id==job,t.c.target=='report_passport')).scalars():passport.update(p.get('values',{}))
        location=passport.get('location');result['passport_location']=location
        result['passport_identity']={k:passport.get(k) for k in ('report_number','test_date')}
        if passport.get('field') and passport.get('well'):
            result['standard_passport']={k:passport.get(k) for k in ('client','field','well','pad','report_number','test_date','formation_temp_c')}
        if isinstance(location,str):
            match=re.search(r'^(.*?),\s*скв\.?\s*([^,;]+)',location,re.I)
            if match:
                field,well=map(str.strip,match.groups());result['passport_well']=well;result['passport_field']=field
                rr,ww,ff=s.lab_report,s.well,s.field
                q=select(rr.c.id).join(ww,ww.c.id==rr.c.well_id).join(ff,ff.c.id==ww.c.field_id).where(ww.c.number==well,func.lower(ff.c.name)==field.lower())
                if passport.get('test_date'):q=q.where(rr.c.report_date==date.fromisoformat(passport['test_date']))
                if passport.get('report_number'):q=q.where(rr.c.report_number==passport['report_number'])
                matches=conn.execute(q).scalars().all()
                if len(matches)==1:result['suggested_report_id']=matches[0]
    return result

def assignment(job):
    with engine().connect() as c:return info(c,job)

class PassportMismatch(ValueError):
    pass


def _check_assignment(c,before,report_id,purpose,confirmed,preserve_existing=False,allow_passport_mismatch=False):
    if purpose not in PURPOSES:raise ValueError('Неизвестное назначение.')
    if confirmed and (purpose=='auto' or not compatible(purpose,before['template'])):raise ValueError('Назначение не соответствует распознанной структуре. Сначала уточните его.')
    if preserve_existing:
        if before['status'] not in ('validated','published'):raise ValueError('Документ не прошёл проверку без ошибок.')
        if report_id is None or not confirmed:raise ValueError('Выберите отчёт и подтвердите принадлежность.')
        if before['report_id'] is not None and (before['report_id']!=report_id or before['confirmed'] and before['purpose']!=purpose):raise ValueError('Существующая привязка отличается. Измените её вручную в журнале загрузок.')
    if report_id is not None:
        if purpose=='journal' or before['template']=='journal':raise ValueError('Журнал относится ко многим объектам; не привязывайте его к одному отчёту.')
        if not confirmed:raise ValueError('Подтвердите назначение и принадлежность отчёту.')
        rr,ww,ff=s.lab_report,s.well,s.field
        selected=c.execute(select(ww.c.number,ff.c.name,rr.c.report_number,rr.c.report_date,ww.c.pad,s.organization.c.name.label('organization')).select_from(rr).join(ww,ww.c.id==rr.c.well_id).join(ff,ff.c.id==ww.c.field_id).join(s.organization,s.organization.c.id==ff.c.organization_id).where(rr.c.id==report_id)).one_or_none()
        if not selected:raise ValueError('Отчёт не найден.')
        mismatch={}
        norm=lambda v:str(v).strip().casefold()
        def compare(label,source,target):
            if source is not None and norm(source)!=norm(target):
                mismatch[label]={'source':str(source),'target':str(target)}
        compare('Скважина',before.get('passport_well'),selected.number)
        compare('Месторождение',before.get('passport_field'),selected.name)
        passport=before.get('standard_passport') or {}
        for k,label,v in [('client','ДО',selected.organization),('field','Месторождение',selected.name),('well','Скважина',selected.number),('pad','Куст',selected.pad),('report_number','Номер отчёта',selected.report_number),('test_date','Дата отчёта',selected.report_date)]:
            compare(label,passport.get(k),v)
        if preserve_existing:
            identity=before.get('passport_identity') or {}
            compare('Номер отчёта',identity.get('report_number'),selected.report_number)
            compare('Дата отчёта',identity.get('test_date'),selected.report_date)
        if mismatch:
            if not allow_passport_mismatch:
                raise PassportMismatch('Паспорт Excel отличается от выбранного отчёта: '+ '; '.join(f'{k}: Excel «{v["source"]}» / отчёт «{v["target"]}»' for k,v in mismatch.items()))
            if not preserve_existing:raise ValueError('Подтверждение расхождения доступно только при проверенной привязке без перезаписи.')
            return mismatch
    return {}


def assignment_warnings(c,job_ids):
    """Last assignment audit event; keep original passport immutable."""
    if not job_ids:return {}
    e=s.event;out={};seen=set()
    for jid,details in c.execute(select(e.c.entity_id,e.c.details).where(e.c.action=='assign_staging',e.c.entity=='import_job',e.c.entity_id.in_(job_ids)).order_by(e.c.id.desc())):
        if jid in seen:continue
        seen.add(jid)
        if (details or {}).get('passport_mismatch'):out[jid]=details['passport_mismatch']
    return out


def _check_other_processing(c,job,report_id,doc=None):
    a,j,u=s.job_assignment,s.import_job,s.document_upload
    if doc is None:doc=c.execute(select(u.c.document_id).join(j,j.c.upload_id==u.c.id).where(j.c.id==job)).scalar_one()
    if c.execute(select(a.c.job_id).join(j,j.c.id==a.c.job_id).join(u,u.c.id==j.c.upload_id).where(a.c.report_id==report_id,a.c.confirmed.is_(True),u.c.document_id==doc,a.c.job_id!=job)).first():raise ValueError('Другая обработка этого оригинала уже привязана к отчёту. Сначала снимите прежнюю привязку.')

def _check_integrity(c,job):
    t=s.candidate
    expected=c.execute(select(t.c.value).where(t.c.job_id==job,t.c.target=='summary')).scalars().first()
    actual=c.execute(select(func.count()).select_from(t).where(t.c.job_id==job,t.c.target.not_in(['summary','raw_sheet_row','validation_issue']))).scalar_one()
    if not expected or expected.get('candidates')!=actual:raise ValueError('Нарушена целостность предыдущей загрузки. Повторно обработайте оригинал.')

def check_assignment(job,report_id,purpose,confirmed,allow_passport_mismatch=False):
    """Read-only preflight for the report-first import UI."""
    with engine().connect() as c:
        before=info(c,job)
        mismatch=_check_assignment(c,before,report_id,purpose,confirmed,preserve_existing=True,allow_passport_mismatch=allow_passport_mismatch)
        _check_other_processing(c,job,report_id)
        _check_integrity(c,job)
        return {'ok':True,'job_id':job,'report_id':report_id,'passport_mismatch':mismatch}


def assign(job,report_id,purpose,confirmed,preserve_existing=False,allow_passport_mismatch=False):
    with engine().begin() as c:
        if report_id is not None:
            # Serialize by original before reading the existing assignment (also protects retries).
            from sqlalchemy import text
            doc=c.execute(select(s.document_upload.c.document_id).join(s.import_job,s.import_job.c.upload_id==s.document_upload.c.id).where(s.import_job.c.id==job)).scalar_one_or_none()
            if doc is None:raise ValueError('Загрузка не найдена.')
            c.execute(text('SELECT pg_advisory_xact_lock(:key)'),{'key':doc})
        before=info(c,job)
        mismatch=_check_assignment(c,before,report_id,purpose,confirmed,preserve_existing,allow_passport_mismatch)
        if report_id is not None:
            _check_other_processing(c,job,report_id,doc)
            if preserve_existing:_check_integrity(c,job)
            if preserve_existing and before['report_id']==report_id and before['confirmed'] and before['purpose']==purpose:return before
        q=pg_insert(s.job_assignment).values(job_id=job,report_id=report_id,purpose=purpose,confirmed=confirmed)
        c.execute(q.on_conflict_do_update(index_elements=['job_id'],set_=dict(report_id=report_id,purpose=purpose,confirmed=confirmed,updated_at=func.now())))
        c.execute(insert(s.event).values(actor='local_user',action='assign_staging',entity='import_job',entity_id=job,details={'before':{k:before[k] for k in ('report_id','purpose','confirmed')},'after':{'report_id':report_id,'purpose':purpose,'confirmed':confirmed},'passport_mismatch':mismatch}))
        return info(c,job)

def groups(job):
    with engine().connect() as c:
        info(c,job)
        q=select(s.issue.c.severity,s.issue.c.code,func.count().label('count')).where(s.issue.c.job_id==job).group_by(s.issue.c.severity,s.issue.c.code).order_by(func.count().desc())
        return [dict(x) for x in c.execute(q).mappings()]

# Review of warnings is a separate, append-only audit decision, not a CORE publication.
# Scope: exact report, category, import job and assignment revision.
def warning_decisions(c,job_ids):
    if not job_ids:return {}
    e=s.event;out={}
    for jid,d in c.execute(select(e.c.entity_id,e.c.details).where(e.c.action=='review_section_warning',e.c.entity=='import_job',e.c.entity_id.in_(job_ids)).order_by(e.c.id.desc())):
        d=d or {}
        key=(jid,d.get('report_id'),d.get('category'),d.get('revision'))
        if key not in out:out[key]=d.get('decision')
    return out


def passport_decisions(c,rows,decisions):
    from app.core.passport_choice import choices,current_choice
    found=choices(c,[r['job_id'] for r in rows])
    for row in rows:
        choice=current_choice(row,found)
        if choice:decisions[(row['job_id'],row['report_id'],'passport',row['updated_at'].isoformat())]=choice
    return found


def warning_state(row,summary,mismatch,ok,category,decisions):
    revision=row['updated_at'].isoformat()
    warnings=int(summary.get('warnings',0));errors=int(summary.get('errors',0))
    blocked=not ok or row['status'] not in ('validated','published') or errors>0
    has_warning=bool(warnings or mismatch)
    decision=decisions.get((row['job_id'],row['report_id'],category,revision)) if has_warning and not blocked else None
    if decision not in ('approved','skipped'):decision=None
    choice=decisions.get((row['job_id'],row['report_id'],'passport',revision))
    if mismatch and not blocked:
        if not choice:decision=None
        elif not warnings:decision='approved'
    return {'passport_choice':choice if mismatch and not blocked else None,'revision':revision,'warning_count':warnings,'error_count':errors,'can_review':has_warning and not blocked,'decision':decision,'blocked':blocked}



def document_warning_state(row,summary,mismatch,ok,counts,decisions):
    """The document overview may reuse decisions from all populated routed leaves.

    An explicit documents decision is independent; a derived green status never
    writes an audit event or overrides a blocked import.
    """
    state=warning_state(row,summary,mismatch,ok,'documents',decisions)
    leaves=[cat for cat,targets in TARGETS.items()
            if routes(row['purpose'],cat) and any(counts.get(t,0)>0 for t in targets)]
    resolved=bool(state['can_review'] and not state['decision'] and leaves and
                  all(warning_state(row,summary,mismatch,ok,cat,decisions)['decision'] for cat in leaves))
    return {**state,'resolved_by_sections':resolved,'can_review':state['can_review'] and not resolved}


def review_warning(report_id,category,job,decision,revision):
    if category not in (*TARGETS,'documents') or decision not in ('approved','skipped'):
        raise ValueError('Недопустимый раздел или решение.')
    a,j,t=s.job_assignment,s.import_job,s.candidate
    with engine().begin() as c:
        # Lock assignment so a stale UI cannot acknowledge a new assignment.
        row=c.execute(select(a.c.job_id,a.c.report_id,a.c.purpose,a.c.updated_at,j.c.status).join(j,j.c.id==a.c.job_id).where(a.c.job_id==job,a.c.report_id==report_id,a.c.confirmed.is_(True)).with_for_update(of=a)).mappings().one_or_none()
        if not row or not routes(row['purpose'],category):raise ValueError('Источник не привязан к этому разделу.')
        _check_integrity(c,job)
        summary=c.execute(select(t.c.value).where(t.c.job_id==job,t.c.target=='summary')).scalar_one()
        if category!='documents' and not c.execute(select(t.c.id).where(t.c.job_id==job,t.c.target.in_(TARGETS[category])).limit(1)).first():raise ValueError('Нет данных для этого раздела.')
        mismatches=assignment_warnings(c,[job]).get(job,{})
        decisions=warning_decisions(c,[job])
        passport_decisions(c,[row],decisions)
        state=warning_state(row,summary,mismatches,True,category,decisions)
        if mismatches and (not state['passport_choice'] or not state['warning_count']):
            raise ValueError('Сначала утвердите параметры отчёта. Отдельно можно обработать предупреждения формата.')
        if revision!=state['revision']:raise ValueError('Привязка изменилась. Обновите раздел.')
        if not state['can_review']:raise ValueError('Нет предупреждений для обработки либо имеются блокирующие ошибки.')
        if state['decision']!=decision:
            c.execute(insert(s.event).values(actor='local_user',action='review_section_warning',entity='import_job',entity_id=job,details={'report_id':report_id,'category':category,'revision':revision,'decision':decision,'previous':state['decision']}))
        return {'ok':True,'decision':decision}


def preview(report_id,category,offset=0,limit=50,job_id=None):
    a,j,u,t=s.job_assignment,s.import_job,s.document_upload,s.candidate
    with engine().connect() as c:
        pred=(a.c.report_id==report_id)&a.c.confirmed.is_(True)
        docs=[dict(r) for r in c.execute(select(a.c.job_id,a.c.report_id,a.c.updated_at,a.c.purpose,j.c.status,u.c.original_name).join(j,j.c.id==a.c.job_id).join(u,u.c.id==j.c.upload_id).where(pred).order_by(a.c.job_id)).mappings()]
        warnings=assignment_warnings(c,[d['job_id'] for d in docs])
        for d in docs:d['passport_mismatch']=warnings.get(d['job_id'],{})
        decisions=warning_decisions(c,[d['job_id'] for d in docs])
        passport_decisions(c,docs,decisions)
        if category not in (*TARGETS,'documents'):return {'documents':[],'rows':[],'total':0}
        docs=[d for d in docs if routes(d['purpose'],category)]
        # Never silently hide old integrity failures: skip affected candidate rows and report why.
        valid=[]
        for d in docs:
            job=d['job_id'];p=t.c.job_id==job
            expected=c.execute(select(t.c.value).where(p,t.c.target=='summary')).scalars().first()
            actual=c.execute(select(func.count()).select_from(t).where(p,t.c.target.not_in(['summary','raw_sheet_row','validation_issue']))).scalar_one()
            d['integrity_ok']=bool(expected and expected.get('candidates')==actual)
            d['section_rows']=1 if category=='documents' else c.execute(select(func.count()).select_from(t).where(p,t.c.target.in_(TARGETS[category]))).scalar_one()
            if category=='documents':
                counts=dict(c.execute(select(t.c.target,func.count()).where(p,t.c.target.not_in(['summary','raw_sheet_row','validation_issue'])).group_by(t.c.target)).all())
                d['warning_review']=document_warning_state(d,expected or {},d['passport_mismatch'],d['integrity_ok'],counts,decisions)
            else:d['warning_review']=warning_state(d,expected or {},d['passport_mismatch'],d['integrity_ok'],category,decisions)
            d.pop('updated_at',None)
            if d['integrity_ok'] and (job_id is None or job_id==job):valid.append(job)
        if category=='documents':return {'documents':docs,'rows':[],'total':len(docs)}
        p=t.c.job_id.in_(valid)&t.c.target.in_(TARGETS[category]);total=c.execute(select(func.count()).select_from(t).where(p)).scalar_one()
        rows=[{**r.value,'job_id':r.job_id} for r in c.execute(select(t.c.value,t.c.job_id).where(p).order_by(t.c.job_id,t.c.id).offset(offset).limit(limit))]
        return {'documents':docs,'rows':rows,'total':total}


def routes(purpose,category):
    """Shared routing for previews and the tree's availability indicators."""
    if category=='documents':return True
    if category in ('hydration','temperature'):return purpose in (category,'report','lab_series')
    if category in SPECIAL.values():return SPECIAL.get(purpose)==category
    if category in ('water','recipes','chem'):return purpose=='report'
    return purpose!='journal'


def section_states(c,report_ids):
    """One grouped query for assigned candidate counts; no per-node calls or RAW JSON transfer."""
    from collections import defaultdict
    states={rid:{k:{'count':0,'state':'empty'} for k in (*TARGETS,'documents','pdf')} for rid in report_ids}
    if not states:return states
    a,j,t=s.job_assignment,s.import_job,s.candidate
    jobs=c.execute(select(a.c.report_id,a.c.job_id,a.c.purpose,a.c.updated_at,j.c.status).join(j,j.c.id==a.c.job_id).where(a.c.report_id.in_(report_ids),a.c.confirmed.is_(True))).mappings().all()
    ids=[r['job_id'] for r in jobs]
    warnings=assignment_warnings(c,ids)
    decisions=warning_decisions(c,ids)
    passport_decisions(c,jobs,decisions)
    totals=defaultdict(dict);summaries={}
    if ids:
        for jid,target,n in c.execute(select(t.c.job_id,t.c.target,func.count()).where(t.c.job_id.in_(ids),t.c.target.not_in(['summary','raw_sheet_row','validation_issue'])).group_by(t.c.job_id,t.c.target)):
            totals[jid][target]=n
        for jid,v in c.execute(select(t.c.job_id,t.c.value).where(t.c.job_id.in_(ids),t.c.target=='summary')):summaries[jid]=v
    def mark(rid,category,n,warning=False,reviewed=False,blocked=False):
        item=states[rid][category];item['count']+=n
        if blocked or item['state']=='error':item['state']='error'
        elif warning or item['state']=='warning':item['state']='warning'
        elif reviewed or item['state']=='reviewed':item['state']='reviewed'
        elif item['count']:item['state']='available'
    for r in jobs:
        jid=r['job_id'];rid=r['report_id'];counts=totals[jid];summary=summaries.get(jid,{})
        ok=summary.get('candidates')==sum(counts.values())
        for category in ('documents',*TARGETS):
            if not routes(r['purpose'],category):continue
            n=1 if category=='documents' else sum(counts.get(k,0) for k in TARGETS[category])
            if not n:continue
            st=(document_warning_state(r,summary,warnings.get(jid,{}),ok,counts,decisions) if category=='documents' else warning_state(r,summary,warnings.get(jid,{}),ok,category,decisions))
            mark(rid,category,n if ok or category=='documents' else 0,st['can_review'] and not st['decision'],bool(st['decision'] or st.get('resolved_by_sections')),st['blocked'])
    # Include existing approved CORE records, not just imported candidates.
    for category,tbl in [('water',s.water_sample),('recipes',s.recipe),('experiments',s.experiment)]:
        for rid,n in c.execute(select(tbl.c.report_id,func.count()).where(tbl.c.report_id.in_(report_ids)).group_by(tbl.c.report_id)):mark(rid,category,n)
    for rid,n in c.execute(select(s.recipe.c.report_id,func.count()).select_from(s.recipe).join(s.recipe_component,s.recipe_component.c.recipe_id==s.recipe.c.id).where(s.recipe.c.report_id.in_(report_ids)).group_by(s.recipe.c.report_id)):mark(rid,'chem',n)
    for rid,fmt in c.execute(select(s.lab_report.c.id,s.document.c.format).join(s.document,s.document.c.id==s.lab_report.c.document_id).where(s.lab_report.c.id.in_(report_ids))):
        if fmt=='pdf':
            mark(rid,'pdf',1)
            mark(rid,'documents',1)
    return states


def hierarchy_values(passport):
    """Only complete, explicit identifiers may create a hierarchy; never use guessed defaults."""
    from app.core.service import prepare_hierarchy
    if not passport or any(not isinstance(passport.get(k),str) or not passport[k].strip() for k in ('client','field','well','report_number','test_date')):
        raise ValueError('Нужен проверенный стандартный report.xlsx с обществом, месторождением, скважиной, номером и датой отчёта.')
    try:
        d=date.fromisoformat(passport['test_date'])
    except ValueError as e:raise ValueError('Некорректная дата паспорта.') from e
    return prepare_hierarchy(organization=passport['client'],field=passport['field'],well=passport['well'],pad=passport.get('pad'),report_number=passport['report_number'],report_date=d,formation_temp_c=passport.get('formation_temp_c'))


def create_report_from_job(job):
    from app.core.service import write_hierarchy
    with engine().begin() as c:
        # Only standard report candidates that have passed parsing and integrity checks.
        before=info(c,job); t=s.candidate
        if before['status']!='validated':raise ValueError('Паспорт должен пройти проверку без ошибок.')
        rows=c.execute(select(t.c.value).where(t.c.job_id==job,t.c.target=='report_passport')).scalars().all()
        summary=c.execute(select(t.c.value).where(t.c.job_id==job,t.c.target=='summary')).scalars().first()
        actual=c.execute(select(func.count()).select_from(t).where(t.c.job_id==job,t.c.target.not_in(['summary','raw_sheet_row','validation_issue']))).scalar_one()
        if len(rows)!=1 or not before.get('standard_passport') or not summary or summary.get('candidates')!=actual or rows[0].get('status')=='error':
            raise ValueError('Не найден единственный целостный стандартный паспорт отчёта.')
        if before.get('report_id') is not None:
            if before.get('confirmed') and before.get('purpose')=='report':return {'report_id':before['report_id'],'reused':True}
            raise ValueError('Загрузка уже связана с отчётом. Проверьте прежнюю привязку.')
        objects=write_hierarchy(c,hierarchy_values(rows[0]['values']))
        return {'report_id':objects['report']['id'],'objects':objects}
