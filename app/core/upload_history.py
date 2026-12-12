"""Read retained uploads, grouped by the *current* report, not invented batch IDs.
The original import timestamp and assignment time are distinct. PDF attachments
come from the report link and its audit event. No CORE publication is performed.
"""
from sqlalchemy import select, func
from . import schema as s
from .db import engine
from app.imports import review


def group_files(reports, files):
    groups={}
    for f in files:
        rid=f.get('report_id')
        if rid in reports:
            key=('report',rid); metadata=reports[rid]
        else:
            key=('journal' if f.get('template')=='journal' else 'unassigned', f['job_id'])
            metadata={}
        g=groups.setdefault(key,{'kind':key[0],'report_id':rid if key[0]=='report' else None,**metadata,'files':[]})
        g['files'].append(f)
    for g in groups.values():
        g['files'].sort(key=lambda f:(f['uploaded_at'] is not None,f['uploaded_at']),reverse=True)
        dates=[f['uploaded_at'] for f in g['files'] if f['uploaded_at'] is not None]
        g['uploaded_at']=max(dates) if dates else None
        g['first_uploaded_at']=min(dates) if dates else None
        g['errors']=sum(f['errors'] for f in g['files'])
        g['warnings']=sum(f['warnings']+len(f.get('passport_mismatch') or {}) for f in g['files'])
        g['attention']=sum(f['state'] in ('error','warning','pending') for f in g['files'])
    return sorted(groups.values(),key=lambda g:(g['uploaded_at'] is not None,g['uploaded_at']),reverse=True)


def history():
    r,w,f,o,j,u,d,a,t,e=s.lab_report,s.well,s.field,s.organization,s.import_job,s.document_upload,s.document,s.job_assignment,s.candidate,s.event
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        reports={x['id']:{'report_number':x['report_number'],'report_date':x['report_date'],'well':x['well'],'pad':x['pad'],'field':x['field'],'organization':x['organization']} for x in c.execute(select(r.c.id,r.c.report_number,r.c.report_date,w.c.number.label('well'),w.c.pad,f.c.name.label('field'),o.c.name.label('organization')).select_from(r).join(w,w.c.id==r.c.well_id).join(f,f.c.id==w.c.field_id).join(o,o.c.id==f.c.organization_id)).mappings()}
        jobs=[dict(x) for x in c.execute(select(j.c.id.label('job_id'),j.c.template,j.c.status,u.c.original_name.label('name'),u.c.created_at.label('uploaded_at'),a.c.report_id,a.c.confirmed,a.c.purpose,a.c.updated_at).select_from(j).join(u,u.c.id==j.c.upload_id).outerjoin(a,a.c.job_id==j.c.id)).mappings()]
        ids=[x['job_id'] for x in jobs]
        summaries=dict(c.execute(select(t.c.job_id,t.c.value).where(t.c.target=='summary')).all())
        counts={}
        for jid,target,n in c.execute(select(t.c.job_id,t.c.target,func.count()).where(t.c.target.not_in(['summary','raw_sheet_row','validation_issue'])).group_by(t.c.job_id,t.c.target)):
            counts.setdefault(jid,{})[target]=n
        issue_counts={}
        for jid,severity,n in c.execute(select(s.issue.c.job_id,s.issue.c.severity,func.count()).group_by(s.issue.c.job_id,s.issue.c.severity)):
            issue_counts.setdefault(jid,{})[severity]=n
        mismatches=review.assignment_warnings(c,ids);decisions=review.warning_decisions(c,ids)
        review.passport_decisions(c,[row for row in jobs if row['confirmed'] and row['report_id'] and row['updated_at']],decisions)
        files=[]
        for row in jobs:
            jid=row['job_id'];summary=summaries.get(jid) or {};ct=counts.get(jid,{})
            ok=bool(summary and summary.get('candidates')==sum(ct.values()))
            errors=max(int(summary.get('errors',0)),issue_counts.get(jid,{}).get('error',0));warnings=max(int(summary.get('warnings',0)),issue_counts.get(jid,{}).get('warning',0))
            mismatch=mismatches.get(jid,{}) if row['confirmed'] and row['report_id'] in reports else {}
            bound=bool(row['confirmed'] and row['report_id'] in reports)
            if not bound:row['report_id']=None
            blocked=not ok or errors>0 or row['status'] in ('rejected','failed')
            processed=False
            if bound and row['updated_at'] is not None and not blocked:
                st=review.document_warning_state(row,{'errors':errors,'warnings':warnings},mismatch,ok,ct,decisions)
                processed=bool(st['decision'] or st.get('resolved_by_sections'))
            state='error' if blocked else 'pending' if row['status'] not in ('validated','published') else 'reviewed' if processed else 'warning' if warnings or mismatch else 'ok'
            files.append({**row,'kind':'excel','state':state,'errors':errors,'warnings':warnings,'passport_mismatch':mismatch,'integrity_ok':ok,'records':ct.get('journal',0) if row['template']=='journal' else sum(ct.values())})
        # An attached PDF has no Excel import_job. Recover its report-specific name/date
        # from the matching audit event, not the shared document creation timestamp.
        attached=[dict(x) for x in c.execute(select(r.c.id.label('report_id'),d.c.id.label('document_id')).select_from(r).join(d,d.c.id==r.c.document_id).where(d.c.format=='pdf')).mappings()]
        pdf_events={}
        for rid,when,details in c.execute(select(e.c.entity_id,e.c.occurred_at,e.c.details).where(e.c.action=='attach_report_pdf',e.c.entity=='report').order_by(e.c.id.desc())):
            details=details or {};pdf_events.setdefault((rid,details.get('after')),(when,details.get('name')))
        for p in attached:
            when,name=pdf_events.get((p['report_id'],p['document_id']),(None,None))
            if not name:
                name=c.execute(select(u.c.original_name).where(u.c.document_id==p['document_id']).order_by(u.c.id.desc()).limit(1)).scalar_one_or_none()
            files.append({**p,'kind':'pdf','name':name or 'report.pdf','uploaded_at':when,'state':'ok','errors':0,'warnings':0,'passport_mismatch':{},'confirmed':True})
    groups=group_files(reports,files)
    return {'groups':groups,'journal_records':sum(f['records'] for f in files if f.get('template')=='journal' and f['state'] not in ('error','pending')),'file_count':len(files)}


def journal_rows(job_id,offset,limit):
    j,t=s.import_job,s.candidate
    with engine().connect() as c:
        if not c.execute(select(j.c.id).where(j.c.id==job_id,j.c.template=='journal')).first():raise ValueError('Журнал испытаний не найден.')
        pred=(t.c.job_id==job_id)&(t.c.target=='journal')
        return {'total':c.execute(select(func.count()).select_from(t).where(pred)).scalar_one(),'rows':c.execute(select(t.c.value).where(pred).order_by(t.c.id).offset(offset).limit(limit)).scalars().all()}
