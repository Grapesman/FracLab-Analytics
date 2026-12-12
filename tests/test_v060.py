from datetime import date,datetime,timezone
from contextlib import contextmanager
from hashlib import sha256
import os,uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,insert
from app.main import app
from app.core import passport_choice as pc,service,schema as s,maintenance
from app.imports import review

MANUAL={'organization':'Test manual','field':'Field A','well':'1','pad':'1','report_number':'A','report_date':'2024-01-02'}
MM={'Скважина':{'source':'2','target':'1'},'Куст':{'source':'3','target':'1'},'Дата отчёта':{'source':'2024-01-01','target':'2024-01-02'}}

def test_variants_keep_original_and_validate_snapshot():
    v=pc.variants(MANUAL,MM)
    assert v['manual']==MANUAL and v['excel']=={**MANUAL,'well':'2','pad':'3','report_date':'2024-01-01'}
    assert MANUAL['well']=='1'
    with pytest.raises(ValueError):pc.variants({**MANUAL,'well':'4'},MM)
    with pytest.raises(ValueError):pc.variants(MANUAL,{'unknown':{'source':'a','target':'b'}})

def test_choice_scope_and_blocking_errors():
    row={'job_id':5,'report_id':9,'status':'validated','updated_at':datetime(2026,1,1,tzinfo=timezone.utc)}
    rev=row['updated_at'].isoformat();choice={'report_id':9,'revision':rev,'source':'excel'}
    assert pc.current_choice(row,{5:choice})==choice
    assert pc.current_choice({**row,'report_id':10},{5:choice}) is None
    assert pc.current_choice({**row,'updated_at':datetime(2026,1,2,tzinfo=timezone.utc)},{5:choice}) is None
    ds={(5,9,'passport',rev):choice}
    for cat in ('water','recipes','chem','documents'):
        assert review.warning_state(row,{},MM,True,cat,ds)['decision']=='approved'
    assert review.warning_state(row,{'warnings':1},MM,True,'water',ds)['decision'] is None
    assert review.warning_state(row,{'errors':1},MM,True,'water',ds)['blocked']
    assert review.warning_state(row,{},MM,False,'water',ds)['passport_choice'] is None

def test_choice_api(monkeypatch):
    calls=[]
    def save(*args):calls.append(args);return {'ok':True,'source':args[2]}
    monkeypatch.setattr(pc,'save',save)
    c=TestClient(app);r=c.post('/api/reports/9/passport-choice',json={'job_id':5,'source':'excel','revision':'rev','previous':None})
    assert r.status_code==200 and calls==[(9,5,'excel','rev',None)]
    assert c.post('/api/reports/9/passport-choice',json={'job_id':0,'source':'excel','revision':'rev'}).status_code==422

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_passport_choice_postgres_roundtrip(monkeypatch):
    from app.core.db import engine
    tag='TEST-'+uuid.uuid4().hex
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):
                with conn.begin_nested():yield conn
            @contextmanager
            def connect(self):yield conn
        monkeypatch.setattr(pc,'engine',lambda:Proxy());monkeypatch.setattr(review,'engine',lambda:Proxy());monkeypatch.setattr(maintenance,'engine',lambda:Proxy())
        def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
        try:
            v=service.prepare_hierarchy(organization=tag,field='A',well='1',pad='1',report_number='A',report_date=date(2024,1,2))
            original=service.write_hierarchy(conn,v);rid=original['report']['id']
            pdf=add(s.document,sha256=sha256((tag+'pdf').encode()).hexdigest(),byte_size=1,format='pdf',storage_key=tag+'.pdf')
            from sqlalchemy import update
            conn.execute(update(s.lab_report).where(s.lab_report.c.id==rid).values(document_id=pdf))
            digest=sha256(tag.encode()).hexdigest();doc=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=tag+'.xlsx');up=add(s.document_upload,document_id=doc,original_name='report.xlsx');job=add(s.import_job,upload_id=up,status='validated',template='report_modern')
            passport={'client':tag,'field':'B','well':'2','pad':'3','report_number':'B','test_date':'2024-01-01'}
            add(s.candidate,job_id=job,target='summary',value={'candidates':2,'warnings':0,'errors':0},status='review')
            for k,values in [('report_passport',passport),('water',{'name':'pH','value':7})]:add(s.candidate,job_id=job,target=k,value={'target':k,'values':values,'status':'review'},status='review')
            review.assign(job,rid,'report',True,True,True)
            rev=review.preview(rid,'water')['documents'][0]['warning_review']['revision']
            pc.save(rid,job,'excel',rev)
            assert pc.identity(conn,rid)['well']=='2' and pc.identity(conn,rid)['report_number']=='B'
            assert review.preview(rid,'water')['documents'][0]['warning_review']['passport_choice']['source']=='excel'
            assert review.section_states(conn,[rid])[rid]['water']['state']=='reviewed'
            assert conn.execute(select(s.lab_report.c.document_id).where(s.lab_report.c.id==rid)).scalar_one()==pdf
            assert review.assignment(job)['report_id']==rid
            with pytest.raises(ValueError):pc.save(rid,job,'manual',rev,None)
            # Old manual field can be deleted after moving the report; the saved
            # manual passport must still recreate it on a later choice.
            fid=original['field']['id'];plan=maintenance.empty_branch_plan(conn,'field',fid)
            assert plan['allowed'] and maintenance.delete_empty_branch('field',fid,plan['token'])['deleted']==2
            pc.save(rid,job,'manual',rev,'excel')
            assert pc.identity(conn,rid)['well']=='1' and pc.identity(conn,rid)['report_number']=='A'
            assert review.preview(rid,'water')['documents'][0]['warning_review']['passport_choice']['source']=='manual'
            # Existing destination report must not be merged or overwritten.
            service.write_hierarchy(conn,service.prepare_hierarchy(organization=tag,field='B',well='2',pad='3',report_number='B',report_date=date(2024,1,1)))
            with pytest.raises(ValueError,match='уже существует'):pc.save(rid,job,'excel',rev,'manual')
            assert pc.identity(conn,rid)['well']=='1'
        finally:tx.rollback()
