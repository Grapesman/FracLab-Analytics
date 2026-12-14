"""Unified import and explicit passport confirmation regressions."""
from datetime import date
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.imports import review

PASSPORT={'client':'Test Org','field':'Test Field','well':'001A','pad':'15','report_number':'DEMO-01','test_date':'2024-02-10','formation_temp_c':89}

def test_hierarchy_from_passport_values():
    p=review.hierarchy_values(PASSPORT)
    assert p['well']=='001A' and p['report_number']=='DEMO-01' and p['report_date']==date(2024,2,10) and p['formation_temp_c']==89
    for k in ('client','field','well','report_number','test_date'):
        with pytest.raises(ValueError):review.hierarchy_values({**PASSPORT,k:None})
    with pytest.raises(ValueError):review.hierarchy_values({**PASSPORT,'test_date':'invalid'})

def test_create_report_requires_confirmation(monkeypatch):
    calls=[]
    monkeypatch.setattr(review,'create_report_from_job',lambda job:calls.append(job) or {'report_id':42})
    c=TestClient(app)
    assert c.post('/api/imports/8/create-report',json={}).status_code==422
    assert not calls
    assert c.post('/api/imports/8/create-report',json={'confirmed':True}).json()=={'report_id':42}
    assert calls==[8]

def test_import_modal_accepts_pdf_and_close():
    text=TestClient(app).get('/').text
    assert 'Импорт файлов' in text and 'id="iclose"' in text and 'id="ifinish"' not in text and 'id="iresult"' in text
    assert 'accept=".xls,.xlsx,.xlsm,.xlsb,.pdf"' in text


@pytest.mark.skipif(__import__('os').getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_create_from_staged_passport_and_reuse():
    from contextlib import contextmanager
    from hashlib import sha256
    import uuid
    from sqlalchemy import insert,select
    from app.core import schema as s
    from app.core.db import engine
    from app.core import service
    from pytest import MonkeyPatch
    token='TEST-'+uuid.uuid4().hex;passport={**PASSPORT,'client':token,'field':token}
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):yield conn
            @contextmanager
            def connect(self):yield conn
        try:
            with MonkeyPatch.context() as mp:
                mp.setattr(review,'engine',lambda:Proxy())
                def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
                digest=sha256(token.encode()).hexdigest()
                doc=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=digest+'.xlsx')
                upload=add(s.document_upload,document_id=doc,original_name='report.xlsx')
                job=add(s.import_job,upload_id=upload,status='validated',template='report_modern')
                add(s.candidate,job_id=job,target='summary',value={'candidates':1},status='review')
                add(s.candidate,job_id=job,target='report_passport',value={'target':'report_passport','values':passport,'status':'review'},status='review')
                r=review.create_report_from_job(job);rid=r['report_id'];assert r['objects']['report']['status']=='created'
                assert review.create_report_from_job(job)['report_id']==rid
                assert review.assign(job,rid,'report',True)['confirmed'] is True
                assert review.create_report_from_job(job)=={'report_id':rid,'reused':True}
                actual=conn.execute(select(s.lab_report.c.report_date,s.lab_report.c.formation_temp_c).where(s.lab_report.c.id==rid)).one()
                assert actual.report_date==date(2024,2,10) and actual.formation_temp_c==89
        finally:tx.rollback()
