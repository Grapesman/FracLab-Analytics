from datetime import datetime, date, timezone
from hashlib import sha256
import os,uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, select
from app.main import app
from app.core import upload_history as h, schema as s

D=datetime(2026,12,11,12,tzinfo=timezone.utc)

def file(**kw):
    return dict(job_id=1,kind='excel',name='report.xlsx',template='report_modern',uploaded_at=D,report_id=1,errors=0,warnings=0,state='ok',**kw) if not kw else {**file(),**kw}

def test_history_grouping_by_report_id_and_actual_upload_dates():
    r={1:{'report_number':'90','report_date':date(2024,7,23)},2:{'report_number':'90','report_date':date(2024,7,24)}}
    newer=D.replace(hour=13)
    files=[file(),file(job_id=2,report_id=2),file(kind='pdf',name='report.pdf',uploaded_at=newer),file(job_id=3,report_id=None,template='journal',name='journal.xlsx'),file(job_id=4,report_id=None,state='error',errors=1)]
    groups=h.group_files(r,files)
    assert len(groups)==4
    g=groups[0];assert g['report_id']==1 and g['uploaded_at']==newer and g['first_uploaded_at']==D
    assert [f['kind'] for f in g['files']]==['pdf','excel']
    assert g['report_date']==date(2024,7,23)
    assert next(g for g in groups if g['kind']=='unassigned')['errors']==1
    assert next(g for g in groups if g['kind']=='journal')['report_id'] is None


def test_history_processed_warning_is_retained_and_unknown_date_not_invented():
    r={1:{'report_number':'1','report_date':date(2024,7,23)}}
    g=h.group_files(r,[file(state='reviewed',warnings=1,passport_mismatch={'ДО':{}}),file(kind='pdf',uploaded_at=None)])[0]
    assert g['warnings']==2 and g['attention']==0
    assert g['files'][-1]['uploaded_at'] is None
    assert h.group_files(r,[file(state='pending')])[0]['attention']==1
    assert h.group_files({},[])==[]


def test_history_api_and_journal_pagination(monkeypatch):
    monkeypatch.setattr(h,'history',lambda:{'groups':[],'journal_records':0,'file_count':0})
    calls=[]
    monkeypatch.setattr(h,'journal_rows',lambda *a:calls.append(a) or {'total':1,'rows':[]})
    c=TestClient(app)
    assert c.get('/api/upload-history').json()=={'groups':[],'journal_records':0,'file_count':0}
    assert c.get('/api/test-journals/5/rows?offset=50&limit=100').status_code==200
    assert calls==[(5,50,100)]
    assert c.get('/api/test-journals/5/rows?limit=201').status_code==422


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_history_postgres_excel_pdf_journal_and_warning(monkeypatch):
    from app.core.db import engine
    token='TEST-'+uuid.uuid4().hex
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as c:
        tx=c.begin()
        class ReadProxy:
            def execution_options(self,**kwargs):return self
            def execute(self,*a,**kw):return c.execute(*a,**kw)
            def __enter__(self):return self
            def __exit__(self,*args):pass
        # history() calls connect().execution_options(); expose a context-compatible proxy.
        class EngineProxy:
            def connect(self):return ReadProxy()
        monkeypatch.setattr(h,'engine',lambda:EngineProxy())
        def add(t,**kw):return c.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
        def doc(name,fmt):
            digest=sha256((token+name).encode()).hexdigest()
            did=add(s.document,sha256=digest,byte_size=1,format=fmt,storage_key=digest+'.'+fmt)
            return did,add(s.document_upload,document_id=did,original_name=name,created_at=D)
        try:
            org=add(s.organization,name=token);field=add(s.field,organization_id=org,name=token);well=add(s.well,field_id=field,number='701',pad='7')
            pdf,_=doc('report.pdf','pdf');rid=add(s.lab_report,well_id=well,report_number='90',report_date=date(2024,7,23),document_id=pdf)
            add(s.event,actor='local_user',action='attach_report_pdf',entity='report',entity_id=rid,occurred_at=D.replace(hour=13),details={'after':pdf,'name':'report-specific.pdf'})
            _,up=doc('report.xlsx','xlsx');jid=add(s.import_job,upload_id=up,status='validated',template='report_modern')
            c.execute(insert(s.job_assignment).values(job_id=jid,report_id=rid,purpose='report',confirmed=True,updated_at=D))
            revision=c.execute(select(s.job_assignment.c.updated_at).where(s.job_assignment.c.job_id==jid)).scalar_one().isoformat()
            add(s.candidate,job_id=jid,target='summary',value={'candidates':1,'warnings':0,'errors':0},status='review')
            add(s.candidate,job_id=jid,target='water',value={'values':{'name':'pH','value':6.8}},status='review')
            add(s.event,actor='local_user',action='assign_staging',entity='import_job',entity_id=jid,details={'passport_mismatch':{'Скважина':{'source':'1','target':'701'}}})
            _,up=doc('journal.xlsx','xlsx');jj=add(s.import_job,upload_id=up,status='validated',template='journal')
            add(s.candidate,job_id=jj,target='summary',value={'candidates':1,'errors':0,'warnings':0},status='review')
            add(s.candidate,job_id=jj,target='journal',value={'values':{'test_number':'90'}},status='review')
            out=h.history();g=next(g for g in out['groups'] if g['report_id']==rid)
            assert len(g['files'])==2 and g['files'][0]['name']=='report-specific.pdf' and g['files'][1]['state']=='warning'
            assert g['uploaded_at']==D.replace(hour=13) and g['attention']==1
            add(s.event,actor='local_user',action='review_section_warning',entity='import_job',entity_id=jid,details={'report_id':rid,'category':'water','revision':revision,'decision':'approved'})
            g=next(g for g in h.history()['groups'] if g['report_id']==rid);assert g['files'][1]['state']=='warning' and g['attention']==1
            add(s.event,actor='local_user',action='choose_report_passport',entity='import_job',entity_id=jid,details={'report_id':rid,'revision':revision,'source':'manual'})
            g=next(g for g in h.history()['groups'] if g['report_id']==rid);assert g['files'][1]['state']=='reviewed' and g['attention']==0
            assert h.journal_rows(jj,0,50)['total']==1
            assert any(g['kind']=='journal' and g['files'][0]['job_id']==jj for g in out['groups'])
        finally:tx.rollback()
