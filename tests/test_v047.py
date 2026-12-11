"""Explicit passport discrepancy acknowledgement does not bypass other checks."""
from datetime import date
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.imports import review
from test_v044 import PASSPORT


class Conn:
    def execute(self,*a):return self
    def one_or_none(self):
        return SimpleNamespace(number='1',name='Different',report_number='First',report_date=date(2026,12,11),pad='1',organization='Other')

BASE={'status':'validated','template':'report_modern','report_id':None,'confirmed':False,'purpose':'report','standard_passport':PASSPORT}


def test_override_only_passport_checks():
    with pytest.raises(review.PassportMismatch):review._check_assignment(Conn(),BASE,42,'report',True,True)
    warning=review._check_assignment(Conn(),BASE,42,'report',True,True,True)
    assert warning['Скважина']=={'source':'001A','target':'1'}
    assert len(warning)==6
    for changes in [{'report_id':43,'confirmed':True},{'status':'rejected'},{'template':'journal'}]:
        with pytest.raises(ValueError) as err:review._check_assignment(Conn(),{**BASE,**changes},42,'report',True,True,True)
        assert not isinstance(err.value,review.PassportMismatch)
    with pytest.raises(ValueError):review._check_assignment(Conn(),BASE,42,'report',False,True,True)
    with pytest.raises(ValueError):review._check_assignment(Conn(),BASE,42,'report',True,False,True)


def test_warning_api_requires_explicit_override(monkeypatch):
    def check(*args,allow_passport_mismatch=False):
        if not allow_passport_mismatch:raise review.PassportMismatch('Паспорт отличается')
        return {'ok':True,'passport_mismatch':{'Скважина':{'source':'001A','target':'1'}}}
    monkeypatch.setattr(review,'check_assignment',check)
    monkeypatch.setattr(review,'assign',lambda job,**kw:kw)
    client=TestClient(app);payload={'report_id':42,'purpose':'report','confirmed':True}
    assert client.post('/api/imports/8/check-assignment',json=payload).json()=={'ok':False,'passport_warning':'Паспорт отличается'}
    assert client.post('/api/imports/8/check-assignment',json={**payload,'allow_passport_mismatch':True}).json()['ok']
    assert client.put('/api/imports/8/assignment',json={**payload,'preserve_existing':True,'allow_passport_mismatch':True}).json()['allow_passport_mismatch']


def test_integrity_still_checked_on_override(monkeypatch):
    from contextlib import contextmanager
    class Proxy:
        @contextmanager
        def connect(self):yield Conn()
    monkeypatch.setattr(review,'engine',lambda:Proxy())
    monkeypatch.setattr(review,'info',lambda c,j:BASE)
    monkeypatch.setattr(review,'_check_other_processing',lambda *a:None)
    def fail(*a):raise ValueError('integrity')
    monkeypatch.setattr(review,'_check_integrity',fail)
    with pytest.raises(ValueError,match='integrity'):review.check_assignment(8,42,'report',True,True)


def test_warning_audit_uses_latest_assignment():
    class Rows:
        def execute(self,*a):return iter([(2,{'passport_mismatch':{}}),(1,{'passport_mismatch':{'well':{'source':'x','target':'y'}}}),(2,{'passport_mismatch':{'old':1}})])
    assert review.assignment_warnings(Rows(),[1,2])=={1:{'well':{'source':'x','target':'y'}}}


@pytest.mark.skipif(__import__('os').getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_override_audit_and_preview_postgres(monkeypatch):
    from contextlib import contextmanager
    from hashlib import sha256
    import uuid
    from sqlalchemy import insert,select
    from app.core import service, schema as s
    from app.core.db import engine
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
            rid=service.write_hierarchy(conn,{**v,'report_date':date(2024,7,24)})['report']['id']
            def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
            digest=sha256(token.encode()).hexdigest()
            doc=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=digest+'.xlsx')
            up=add(s.document_upload,document_id=doc,original_name='report.xlsx')
            job=add(s.import_job,upload_id=up,status='validated',template='report_modern')
            add(s.candidate,job_id=job,target='summary',value={'candidates':2},status='review')
            add(s.candidate,job_id=job,target='report_passport',value={'target':'report_passport','values':passport,'status':'review'},status='review')
            add(s.candidate,job_id=job,target='water',value={'target':'water','values':{'name':'pH','value':6.8},'status':'review'},status='review')
            with pytest.raises(review.PassportMismatch):review.check_assignment(job,rid,'report',True)
            assert review.check_assignment(job,rid,'report',True,True)['passport_mismatch']['Дата отчёта']['source']=='2024-07-23'
            assert review.assignment(job)['report_id'] is None
            assert review.assign(job,rid,'report',True,True,True)['report_id']==rid
            assert review.assignment_warnings(conn,[job])[job]['Дата отчёта']['target']=='2024-07-24'
            assert review.section_states(conn,[rid])[rid]['water']['state']=='warning'
            assert review.preview(rid,'water')['documents'][0]['passport_mismatch']
            assert conn.execute(select(s.candidate.c.value).where(s.candidate.c.job_id==job,s.candidate.c.target=='report_passport')).scalar_one()['values']==passport
        finally:tx.rollback()
