"""Report-first workflow, default values and safe import preflight."""
from datetime import date
from types import SimpleNamespace
from contextlib import contextmanager
import os, uuid
from hashlib import sha256
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core import service, schema as s
from app.imports import review, store
from test_v043 import sample_pdf
from test_v044 import PASSPORT

BASE={'organization':'Test Org','field':'Test Field','well':'001A','pad':'15','report_number':'DEMO-01','report_date':'2024-02-10'}


def test_create_full_report_requires_identifiers_and_applies_default(monkeypatch):
    seen=[]
    monkeypatch.setattr(service,'create_hierarchy',lambda **kw:seen.append(kw) or {'report':{'id':42}})
    c=TestClient(app)
    for key in BASE:
        bad={k:v for k,v in BASE.items() if k!=key}
        assert c.post('/api/reports/create',json=bad).status_code==422
    for k in ('pad','report_number'):
        assert c.post('/api/reports/create',json={**BASE,k:' '}).status_code==422
    assert c.post('/api/reports/create',json={**BASE,'formation_temp_c':-274}).status_code==422
    assert not seen
    assert c.post('/api/reports/create',json=BASE).json()['objects']['report']['id']==42
    assert seen[-1]['formation_temp_c']==89 and seen[-1]['report_date']==date(2024,2,10)
    assert c.post('/api/reports/create',json={**BASE,'formation_temp_c':90}).status_code==201
    assert seen[-1]['formation_temp_c']==90


def test_pdf_preflight_does_not_attach(monkeypatch):
    from app.core import report_pdf
    monkeypatch.setattr(report_pdf,'attach',lambda *a,**kw:pytest.fail('Preflight must not attach PDF'))
    c=TestClient(app)
    assert c.post('/api/import-pdf-check',files={'file':('report.pdf',sample_pdf())}).json()['ok']
    assert c.post('/api/import-pdf-check',files={'file':('report.pdf',b'not pdf')}).status_code==422


def test_preflight_route_and_preserve_flag(monkeypatch):
    seen=[]
    monkeypatch.setattr(review,'check_assignment',lambda *a:seen.append(a) or {'ok':True})
    monkeypatch.setattr(review,'assign',lambda job,**kw:kw)
    c=TestClient(app);payload={'report_id':42,'purpose':'report','confirmed':True}
    assert c.post('/api/imports/8/check-assignment',json=payload).json()['ok']
    assert seen==[(8,42,'report',True)]
    assert c.put('/api/imports/8/assignment',json={**payload,'preserve_existing':True}).json()['preserve_existing'] is True
    assert c.post('/api/imports/8/check-assignment',json={**payload,'report_id':0}).status_code==422


def test_journal_only_route(monkeypatch):
    seen=[]
    monkeypatch.setattr(store,'store',lambda data,name,**kw:seen.append(kw) or {'ok':True})
    c=TestClient(app);r=c.post('/api/imports',files={'file':('journal.xlsx',b'example')},data={'journal_only':'true'})
    assert r.status_code==201 and seen==[{'purpose':'journal','journal_only':True}]


def test_preflight_rejects_bad_passport_and_preserves_existing():
    selected=SimpleNamespace(number='001A',name='Test Field',report_number='DEMO-01',report_date=date(2024,2,10),pad='15',organization='Test Org')
    class Conn:
        def execute(self,*a):return self
        def one_or_none(self):return selected
    conn=Conn();before={'status':'validated','template':'report_modern','report_id':None,'confirmed':False,'purpose':'report','standard_passport':PASSPORT}
    review._check_assignment(conn,before,42,'report',True,True)
    for k,v in [('client','Different'),('field','Different'),('well','1'),('pad','16'),('report_number','91'),('test_date','2024-02-11')]:
        with pytest.raises(ValueError):review._check_assignment(conn,{**before,'standard_passport':{**PASSPORT,k:v}},42,'report',True,True)
    for changes in [{'report_id':43,'confirmed':True},{'status':'rejected'},{'template':'journal'}]:
        with pytest.raises(ValueError):review._check_assignment(conn,{**before,**changes},42,'report',True,True)
    with pytest.raises(ValueError):review._check_assignment(conn,before,None,'report',True,True)
    with pytest.raises(ValueError):review._check_assignment(conn,before,42,'report',False,True)
    with pytest.raises(ValueError):review._check_assignment(conn,{**before,'standard_passport':None,'passport_identity':{'test_date':'2024-02-11'}},42,'report',True,True)


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_report_first_real_preflight_and_repeat(monkeypatch):
    from app.core.db import engine
    from sqlalchemy import insert,select
    token='TEST-'+uuid.uuid4().hex;passport={**PASSPORT,'client':token,'field':token}
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):yield conn
            @contextmanager
            def connect(self):yield conn
        try:
            monkeypatch.setattr(review,'engine',lambda:Proxy())
            v=review.hierarchy_values(passport)
            rid=service.write_hierarchy(conn,v)['report']['id']
            other=service.write_hierarchy(conn,{**v,'report_date':date(2024,7,24)})['report']['id']
            def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
            digest=sha256(token.encode()).hexdigest()
            doc=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=digest+'.xlsx')
            up=add(s.document_upload,document_id=doc,original_name='report.xlsx')
            job=add(s.import_job,upload_id=up,status='validated',template='report_modern')
            add(s.candidate,job_id=job,target='summary',value={'candidates':1},status='review')
            add(s.candidate,job_id=job,target='report_passport',value={'target':'report_passport','values':passport,'status':'review'},status='review')
            assert review.check_assignment(job,rid,'report',True)['ok']
            assert review.assignment(job)['report_id'] is None
            with pytest.raises(ValueError):review.check_assignment(job,other,'report',True)
            assert review.assign(job,rid,'report',True,preserve_existing=True)['report_id']==rid
            assert review.assign(job,rid,'report',True,preserve_existing=True)['report_id']==rid
            with pytest.raises(ValueError):review.assign(job,other,'report',True,preserve_existing=True)
            assert conn.execute(select(s.job_assignment.c.report_id).where(s.job_assignment.c.job_id==job)).scalar_one()==rid
        finally:tx.rollback()
