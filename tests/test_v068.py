"""Scoped delete plans and preservation of unrelated records; never clear a user's DB."""
from datetime import date
from contextlib import contextmanager
import os,uuid
import pytest
from sqlalchemy import create_engine,insert,select,update, text
from fastapi.testclient import TestClient
from app.core import scoped_delete as d,schema as s
from app.main import app


def fixture(c):
    tag='TEST-'+uuid.uuid4().hex
    def add(t,**v):return c.execute(insert(t).values(**v).returning(t.c.id)).scalar_one()
    def branch(name):
        org=add(s.organization,name=tag+name);field=add(s.field,organization_id=org,name='Field');well=add(s.well,field_id=field,number='1',pad='2');op=add(s.frac_operation,well_id=well,operation_key='O');report=add(s.lab_report,well_id=well,operation_id=op,report_number='R',report_date=date(2024,1,1));return org,field,well,op,report
    a=branch('A');b=branch('B')
    doc=add(s.document,sha256=uuid.uuid4().hex*2,byte_size=1,format='xlsx',storage_key=tag)
    u=add(s.document_upload,document_id=doc,original_name='test.xlsx',well_id=a[2]);job=add(s.import_job,upload_id=u,status='validated')
    c.execute(insert(s.job_assignment).values(job_id=job,report_id=a[4],purpose='report',confirmed=True))
    candidate=add(s.candidate,job_id=job,target='water',value={'values':{'v':1}},status='candidate')
    other=add(s.import_job,upload_id=u,status='validated');c.execute(insert(s.job_assignment).values(job_id=other,report_id=b[4],purpose='report',confirmed=True))
    journal=add(s.import_job,upload_id=u,status='validated');c.execute(insert(s.job_assignment).values(job_id=journal,purpose='journal',confirmed=True))
    c.execute(update(s.lab_report).where(s.lab_report.c.id==a[4]).values(document_id=doc))
    return a,b,doc,u,job,other,journal,candidate


def verify(c):
    a,b,doc,u,job,other,journal,candidate=fixture(c)
    def exists(t,id_):return c.execute(select(t.c.id).where(t.c.id==id_)).first() is not None
    # Operations detach reports, without deleting their results.
    p=d.plan(c,'operation',a[3])[0];assert any('отвязка от операции' in g['label'] for g in p['groups']);d.execute(c,'operation',a[3],p['token']);assert not exists(s.frac_operation,a[3]);assert exists(s.lab_report,a[4]);assert exists(s.import_job,job)
    assert c.execute(select(s.lab_report.c.operation_id).where(s.lab_report.c.id==a[4])).scalar_one() is None
    # Stale preview must fail before any mutation.
    p=d.plan(c,'organization',a[0])[0];c.execute(update(s.well).where(s.well.c.id==a[2]).values(display_name='new'))
    with pytest.raises(ValueError,match='изменился'):d.execute(c,'organization',a[0],p['token'])
    assert exists(s.organization,a[0]) and exists(s.import_job,job)
    p=d.plan(c,'organization',a[0])[0];assert any('PDF' in g['label'] for g in p['groups']);d.execute(c,'organization',a[0],p['token'])
    for t,id_ in zip((s.organization,s.field,s.well,s.frac_operation,s.lab_report),a):assert not exists(t,id_)
    for t,id_ in zip((s.organization,s.field,s.well,s.frac_operation,s.lab_report),b):assert exists(t,id_)
    assert not exists(s.import_job,job) and not exists(s.candidate,candidate)
    assert exists(s.import_job,other) and exists(s.import_job,journal) and exists(s.document,doc) and exists(s.document_upload,u)
    assert c.execute(select(s.document_upload.c.well_id).where(s.document_upload.c.id==u)).scalar_one() is None
    # Independent upload deletion does not delete the report.
    p=d.plan(c,'upload',other)[0];d.execute(c,'upload',other,p['token']);assert exists(s.lab_report,b[4]) and not exists(s.import_job,other)
    p=d.plan(c,'report',b[4])[0];d.execute(c,'report',b[4],p['token']);assert exists(s.well,b[2]) and not exists(s.lab_report,b[4])
    p=d.plan(c,'well',b[2])[0];d.execute(c,'well',b[2],p['token']);assert not exists(s.well,b[2]) and exists(s.field,b[1])
    p=d.plan(c,'field',b[1])[0];d.execute(c,'field',b[1],p['token']);assert not exists(s.field,b[1]) and exists(s.organization,b[0])
    assert c.execute(select(s.event.c.id).where(s.event.c.action=='delete_scoped',s.event.c.entity_id==a[0])).first()


@pytest.fixture
def sqlite_conn():
    # Exercise actual SELECT/UPDATE/DELETE SQL on isolated in-memory tables. PostgreSQL-specific
    # constraints, grants and locks are separately covered by the opt-in PostgreSQL test.
    e=create_engine('sqlite://');
    with e.begin() as c:
        for name in ('core','raw','staging','audit'):c.exec_driver_sql(f"ATTACH DATABASE ':memory:' AS {name}")
        for t in s.metadata.tables.values():
            cols=[]
            for col in t.columns:
                ty='INTEGER' if col.primary_key or 'INT' in str(col.type).upper() else 'TEXT'
                cols.append('"'+col.name+'" '+ty+(' PRIMARY KEY' if col.primary_key else ''))
            c.exec_driver_sql('CREATE TABLE '+t.fullname+' ('+', '.join(cols)+')')
        yield c


def test_scoped_deletion_sql(sqlite_conn):verify(sqlite_conn)


def test_published_and_cross_report_protection(sqlite_conn):
    c=sqlite_conn;a,b,doc,u,job,*_=fixture(c)
    c.execute(update(s.import_job).where(s.import_job.c.id==job).values(status='published'))
    with pytest.raises(ValueError,match='опубликованные'):d.plan(c,'organization',a[0])
    with pytest.raises(ValueError,match='опубликованные'):d.plan(c,'upload',job)
    c.execute(update(s.import_job).where(s.import_job.c.id==job).values(status='validated'))
    # CORE dependent rows are explicitly scoped (not shared reagent/unit dictionaries).
    exp=c.execute(insert(s.experiment).values(report_id=a[4],experiment_key='x').returning(s.experiment.c.id)).scalar_one()
    sample=c.execute(insert(s.water_sample).values(report_id=a[4],sample_key='s').returning(s.water_sample.c.id)).scalar_one()
    cross=c.execute(insert(s.lab_result).values(report_id=b[4],water_sample_id=sample,parameter_code='x').returning(s.lab_result.c.id)).scalar_one()
    with pytest.raises(ValueError,match='другого отчёта'):d.plan(c,'report',a[4])
    c.execute(update(s.lab_result).where(s.lab_result.c.id==cross).values(report_id=a[4]))
    meas=c.execute(insert(s.measurement).values(experiment_id=exp,source_row=1).returning(s.measurement.c.id)).scalar_one()
    p=d.plan(c,'report',a[4])[0];d.execute(c,'report',a[4],p['token']);assert not c.execute(select(s.measurement.c.id).where(s.measurement.c.id==meas)).first()
    assert c.execute(select(s.lab_report.c.id).where(s.lab_report.c.id==b[4])).first()


def test_delete_plan_api(monkeypatch):
    seen=[];monkeypatch.setattr(d,'preview',lambda *a:{'name':'Test','groups':[],'token':'a'*64});monkeypatch.setattr(d,'remove',lambda *a:seen.append(a) or {'ok':True});c=TestClient(app);url='/api/maintenance/delete-plan/organization/1'
    assert c.get(url).json()['token']=='a'*64
    assert c.post(url,json={'confirmation':'yes','token':'a'*64}).status_code==422
    assert c.post(url,json={'confirmation':'УДАЛИТЬ','token':'a'*64}).status_code==200
    assert seen==[('organization',1,'a'*64)]


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_scoped_deletion_postgres(monkeypatch):
    # Roll back fixture and deletions. Exercise app-role privileges and lock acquisition.
    from app.core.db import engine
    with engine().connect() as c:
        tx=c.begin()
        try:
            c.execute(text('LOCK TABLE '+d.dm.TABLE_NAMES+' IN SHARE ROW EXCLUSIVE MODE'))
            verify(c)
        finally:tx.rollback()
