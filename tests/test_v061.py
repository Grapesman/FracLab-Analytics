from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile
import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from app.main import app
from app.core import document_bundle as bundle
from app.imports import review


def test_legacy_warning_does_not_save_passport():
    row={'job_id':5,'report_id':9,'status':'validated','purpose':'report','updated_at':datetime(2026,1,1,tzinfo=timezone.utc)}
    rev=row['updated_at'].isoformat();mm={'Скважина':{'source':'2','target':'1'}}
    ds={(5,9,cat,rev):'approved' for cat in ('water','recipes','chem','documents')}
    for cat in ('water','recipes','chem','documents'):
        state=review.warning_state(row,{},mm,True,cat,ds)
        assert state['decision'] is None and state['can_review'] and not state['passport_choice']
    assert not review.document_warning_state(row,{},mm,True,{'water':1,'recipe':1},ds)['resolved_by_sections']
    ds[(5,9,'passport',rev)]={'source':'excel'}
    assert review.warning_state(row,{},mm,True,'water',ds)['decision']=='approved'


def test_zip_original_bytes_names_and_duplicate_names(tmp_path,monkeypatch):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    def row(name,payload):
        digest=sha256(payload).hexdigest();key=digest+'.xlsx';(tmp_path/key).write_bytes(payload)
        return {'original_name':name,'storage_key':key,'sha256':digest}
    rows=[row('../данные.xlsx',b'excel one'),row('данные.xlsx',b'excel two')]
    out=BytesIO();bundle.write_zip(rows,('report.pdf',b'%PDF-test'),out)
    with ZipFile(out) as z:
        assert z.namelist()==['данные.xlsx','данные (2).xlsx','report.pdf']
        assert z.read('данные.xlsx')==b'excel one' and z.read('данные (2).xlsx')==b'excel two'
        assert z.read('report.pdf')==b'%PDF-test'
    with pytest.raises(ValueError):bundle.write_zip([{**rows[0],'sha256':'bad'}],None,BytesIO())
    with pytest.raises(ValueError):bundle.read_original({**rows[0],'storage_key':'../outside'})


def test_archive_endpoint(monkeypatch):
    out=BytesIO();bundle.write_zip([],('report.pdf',b'%PDF-test'),out)
    monkeypatch.setattr(bundle,'build',lambda rid:('Отчёт 1.zip',out))
    response=TestClient(app).get('/api/reports/1/documents/archive')
    assert response.status_code==200 and response.headers['content-type']=='application/zip'
    with ZipFile(BytesIO(response.content)) as z:assert z.namelist()==['report.pdf']
    assert out.closed
    def missing(rid):raise FileNotFoundError()
    monkeypatch.setattr(bundle,'build',missing)
    assert TestClient(app).get('/api/reports/1/documents/archive').status_code==404


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_identity_update_permissions_as_application_role():
    from app.core.db import engine
    with engine().connect() as c:
        assert c.execute(text('select current_user')).scalar_one()=='grp_app'
        for col in ('well_id','report_number','report_date'):
            assert c.execute(text("select has_column_privilege(current_user,'core.lab_report',:col,'UPDATE')"),{'col':col}).scalar_one(),col


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_archive_only_current_report_postgres(tmp_path,monkeypatch):
    from app.core import schema as s, service, report_pdf
    from app.core.db import engine
    from sqlalchemy import insert
    from datetime import date
    import uuid
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    tag='TEST-'+uuid.uuid4().hex
    with engine().connect().execution_options(isolation_level='REPEATABLE READ') as conn:
        tx=conn.begin()
        class Proxy:
            def execution_options(self,**kwargs):return self
            def execute(self,*a,**kw):return conn.execute(*a,**kw)
            def __enter__(self):return self
            def __exit__(self,*args):pass
        class EngineProxy:
            def connect(self):return Proxy()
        monkeypatch.setattr(bundle,'engine',lambda:EngineProxy())
        def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
        def original(name,fmt,body):
            digest=sha256(body).hexdigest();key=digest+'.'+fmt;(tmp_path/key).write_bytes(body)
            doc=add(s.document,sha256=digest,byte_size=len(body),format=fmt,storage_key=key)
            return doc,add(s.document_upload,document_id=doc,original_name=name)
        try:
            def report(n):return service.write_hierarchy(conn,service.prepare_hierarchy(organization=tag,field='A',well='1',pad='1',report_number=n,report_date=date(2024,1,1)))['report']['id']
            r1,r2=report('1'),report('2')
            for rid,content in [(r1,b'first excel'),(r2,b'other excel')]:
                _,up=original('report.xlsx','xlsx',content+tag.encode());job=add(s.import_job,upload_id=up,status='validated',template='report_modern')
                conn.execute(insert(s.job_assignment).values(job_id=job,report_id=rid,purpose='report',confirmed=True))
            pdf=b'%PDF-1.4\n'+tag.encode()+b'\n%%EOF';did,_=original('report.pdf','pdf',pdf)
            from sqlalchemy import update
            conn.execute(update(s.lab_report).where(s.lab_report.c.id==r1).values(document_id=did))
            name,fp=bundle.build(r1)
            with fp,ZipFile(fp) as z:
                assert set(z.namelist())=={'report.xlsx','report.pdf'}
                assert z.read('report.xlsx')==b'first excel'+tag.encode() and z.read('report.pdf')==pdf
            name,fp=bundle.build(r2)
            with fp,ZipFile(fp) as z:assert z.namelist()==['report.xlsx'] and z.read('report.xlsx')==b'other excel'+tag.encode()
        finally:tx.rollback()
