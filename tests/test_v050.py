"""Warning acknowledgement is scoped to the current assignment and cannot publish CORE."""
from datetime import datetime, timezone
import os
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.imports import review

ROW={'job_id':5,'report_id':9,'status':'validated','updated_at':datetime(2026,1,1,tzinfo=timezone.utc)}
MISMATCH={'Скважина':{'source':'701','target':'1'}}
REV=ROW['updated_at'].isoformat()

def test_decisions_are_per_source_section_revision():
    ds={(5,9,'water',REV):'approved',(5,9,'chem',REV):'skipped'}
    assert review.warning_state(ROW,{'warnings':1},{},True,'water',ds)['decision']=='approved'
    assert review.warning_state(ROW,{'warnings':1},{},True,'chem',ds)['decision']=='skipped'
    assert review.warning_state(ROW,{'warnings':1},{},True,'recipes',ds)['decision'] is None
    assert review.warning_state({**ROW,'report_id':10},{},MISMATCH,True,'water',ds)['decision'] is None
    assert review.warning_state({**ROW,'updated_at':datetime(2026,1,2,tzinfo=timezone.utc)},{},MISMATCH,True,'water',ds)['decision'] is None
    assert review.warning_state({**ROW,'job_id':6},{},MISMATCH,True,'water',ds)['decision'] is None
    # Old section acknowledgement cannot resolve an identity discrepancy.
    assert review.warning_state(ROW,{},MISMATCH,True,'water',ds)['decision'] is None

def test_errors_and_integrity_cannot_be_approved():
    ds={(5,9,'water',REV):'approved'}
    for r,s,ok in [(ROW,{'errors':1},True),(ROW,{},False),({**ROW,'status':'rejected'},{},True)]:
        st=review.warning_state(r,s,MISMATCH,ok,'water',ds)
        assert st['blocked'] and not st['can_review'] and st['decision'] is None
    assert not review.warning_state(ROW,{}, {},True,'water',ds)['can_review']
    assert review.warning_state(ROW,{'warnings':2},{},True,'water',{})['can_review']

def test_warning_endpoint(monkeypatch):
    calls=[]
    def save(*args):calls.append(args);return {'ok':True,'decision':args[3]}
    monkeypatch.setattr(review,'review_warning',save)
    c=TestClient(app);r=c.post('/api/reports/9/warnings/water',json={'job_id':5,'decision':'approved','revision':REV})
    assert r.status_code==200 and r.json()['decision']=='approved' and calls==[(9,'water',5,'approved',REV)]
    assert c.post('/api/reports/9/warnings/water',json={'job_id':0,'decision':'approved','revision':REV}).status_code==422

def test_latest_warning_decision_wins():
    class Conn:
        def execute(self,*a):
            base={'report_id':9,'category':'water','revision':REV}
            return iter([(5,{**base,'decision':'skipped'}),(5,{**base,'decision':'approved'})])
    assert review.warning_decisions(Conn(),[5])=={(5,9,'water',REV):'skipped'}

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_warning_decision_persistence_postgres(monkeypatch):
    from contextlib import contextmanager
    from hashlib import sha256
    import uuid
    from sqlalchemy import insert,select,func
    from app.core import service, schema as s
    from app.core.db import engine
    token='TEST-'+uuid.uuid4().hex
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):yield conn
            @contextmanager
            def connect(self):yield conn
        try:
            monkeypatch.setattr(review,'engine',lambda:Proxy())
            from datetime import date
            passport={'client':token,'field':token,'well':'701','pad':'7','report_number':'90','test_date':'2024-07-23'}
            rid=service.write_hierarchy(conn,{**review.hierarchy_values(passport),'report_date':date(2024,7,23)})['report']['id']
            def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
            digest=sha256(token.encode()).hexdigest()
            doc=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=digest+'.xlsx')
            up=add(s.document_upload,document_id=doc,original_name='report.xlsx')
            job=add(s.import_job,upload_id=up,status='validated',template='report_modern')
            add(s.candidate,job_id=job,target='summary',value={'candidates':3,'warnings':1,'errors':0},status='review')
            for target,values in [('report_passport',passport),('water',{'name':'pH','value':6.8}),('recipe',{'name':'R','value':{'min':1,'max':2}})]:
                add(s.candidate,job_id=job,target=target,value={'target':target,'values':values,'status':'review'},status='review')
            review.assign(job,rid,'report',True,True,True)
            before=conn.execute(select(func.count()).select_from(s.lab_result)).scalar_one()
            st=review.preview(rid,'water')['documents'][0]['warning_review'];assert st['can_review'] and not st['decision']
            with pytest.raises(ValueError):review.review_warning(rid,'water',job,'approved','stale')
            review.review_warning(rid,'water',job,'approved',st['revision'])
            assert review.preview(rid,'water')['documents'][0]['warning_review']['decision']=='approved'
            assert review.preview(rid,'recipes')['documents'][0]['warning_review']['decision'] is None
            states=review.section_states(conn,[rid])[rid];assert states['water']['state']=='reviewed' and states['recipes']['state']=='warning'
            review.review_warning(rid,'water',job,'skipped',st['revision'])
            assert review.preview(rid,'water')['documents'][0]['warning_review']['decision']=='skipped'
            assert conn.execute(select(func.count()).select_from(s.lab_result)).scalar_one()==before
            assert not review.assignment_warnings(conn,[job]).get(job)
            assert review.section_states(conn,[rid])[rid]['documents']['state']=='warning'
            for cat in ('recipes','chem'):
                state=review.preview(rid,cat)['documents'][0]['warning_review']
                review.review_warning(rid,cat,job,'approved',state['revision'])
            docstate=review.preview(rid,'documents')['documents'][0]['warning_review']
            assert docstate['resolved_by_sections'] and not docstate['can_review']
            assert review.section_states(conn,[rid])[rid]['documents']['state']=='reviewed'
        finally:tx.rollback()


def test_document_status_reuses_only_all_populated_section_decisions():
    row={**ROW,'purpose':'report'}
    counts={'report_passport':1,'water':9,'recipe':7}
    ds={(5,9,cat,REV):'approved' for cat in ('water','recipes')}
    pending=review.document_warning_state(row,{'warnings':1},{},True,counts,ds)
    assert pending['can_review'] and not pending['resolved_by_sections']
    ds[(5,9,'chem',REV)]='skipped'
    done=review.document_warning_state(row,{'warnings':1},{},True,counts,ds)
    assert done['resolved_by_sections'] and not done['can_review'] and done['decision'] is None
    assert review.document_warning_state(row,{'warnings':1},{},False,counts,ds)['blocked']
    assert not review.document_warning_state(row,{'errors':1},{},True,counts,ds)['resolved_by_sections']
    assert not review.document_warning_state(row,{'warnings':1},{},True,{'report_passport':1},ds)['resolved_by_sections']
    assert not review.document_warning_state(row,{'warnings':1},{},True,{**counts,'hydration_curve':17},ds)['resolved_by_sections']
    ds[(5,9,'documents',REV)]='approved'
    explicit=review.document_warning_state(row,{'warnings':1},{},True,counts,ds)
    assert explicit['decision']=='approved' and not explicit['resolved_by_sections']
    assert not review.document_warning_state({**row,'report_id':10},{'warnings':1},{},True,counts,ds)['resolved_by_sections']
