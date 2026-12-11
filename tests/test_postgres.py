"""Opt-in integration test: transaction rolls back; requires migrated PostgreSQL and app role."""
import os
import uuid
import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from app.core.db import engine
from app.core import schema as s

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_postgres_constraints_and_privileges():
    token='TEST-'+uuid.uuid4().hex
    with engine().connect() as conn:
        tx=conn.begin()
        try:
            def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
            o=add(s.organization,name=token); f=add(s.field,organization_id=o,name=token)
            w=add(s.well,field_id=f,number='001A'); w2=add(s.well,field_id=f,number='002')
            op=add(s.frac_operation,well_id=w2,operation_key='1')
            r=add(s.lab_report,well_id=w,report_number='103')
            assert conn.execute(select(s.lab_report.c.operation_id).where(s.lab_report.c.id==r)).scalar_one() is None
            with pytest.raises(IntegrityError):
                with conn.begin_nested():add(s.lab_report,well_id=w,report_number='104',operation_id=op)
            with pytest.raises(IntegrityError):
                with conn.begin_nested():add(s.well,field_id=f,number='001A')
        finally:tx.rollback()


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_hierarchy_creation_reuse_conflicts_and_audit():
    from datetime import date
    from app.core import service
    token='TEST-'+uuid.uuid4().hex
    base=dict(organization=token,field=token,well='005A',report_number='103',report_date=date(2026,6,6))
    with engine().connect() as conn:
        tx=conn.begin()
        try:
            def write(**kwargs):return service.write_hierarchy(conn,service.prepare_hierarchy(**{**base,**kwargs}))
            first=write()
            assert set(first)=={'organization','field','well','report'}
            assert all(x['status']=='created' for x in first.values())
            repeat=write()
            assert all(x['status']=='reused' and x['id']==first[k]['id'] for k,x in repeat.items())
            filled=write(pad='01',formation_temp_c=90,operation_key='1',operation_date=date(2026,6,7))
            assert filled['well']['status']=='updated' and filled['report']['status']=='updated' and filled['operation']['status']=='created'
            row=conn.execute(select(s.lab_report).where(s.lab_report.c.id==first['report']['id'])).mappings().one()
            assert row['operation_id']==filled['operation']['id'] and row['formation_temp_c']==90
            with pytest.raises(ValueError):
                with conn.begin_nested():write(operation_key='2',formation_temp_c=91)
            assert conn.execute(select(s.frac_operation).where(s.frac_operation.c.well_id==first['well']['id'],s.frac_operation.c.operation_key=='2')).first() is None
            with pytest.raises(ValueError):
                with conn.begin_nested():write(pad='99')
            assert conn.execute(select(s.well.c.pad).where(s.well.c.id==first['well']['id'])).scalar_one()=='01'
            assert conn.execute(select(s.event).where(s.event.c.entity=='report',s.event.c.entity_id==row['id'],s.event.c.action=='fill_missing')).first() is not None
            no_report=write(well='0002',report_number=None,report_date=None)
            assert 'report' not in no_report and 'operation' not in no_report
            # NULL report date remains unique under PostgreSQL NULLS NOT DISTINCT.
            a=write(report_number='104',report_date=None); b=write(report_number='104',report_date=None)
            assert a['report']['id']==b['report']['id'] and b['report']['status']=='reused'
        finally:tx.rollback()


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_staging_import_transaction(tmp_path,monkeypatch):
    from contextlib import contextmanager
    from io import BytesIO
    from openpyxl import Workbook
    from app.imports import store
    from sqlalchemy import func
    w=Workbook();sht=w.active;sht.title='Test'
    sht.append(['Ramp NO','Cycle No','Ramp Step No','Elapsed Time(min)','Sample Temp (°C)','Shear Rate(1/s)','Viscosity (mPa.s)'])
    sht.append([1,1,0,1,90,100,'invalid-'+uuid.uuid4().hex]);b=BytesIO();w.save(b);data=b.getvalue()
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def connect(self):yield conn
            @contextmanager
            def begin(self):yield conn
        monkeypatch.setattr(store,'engine',lambda:Proxy())
        try:
            before=conn.execute(select(func.count()).select_from(s.measurement)).scalar_one()
            r=store.store(data,'test.xlsx');assert r['status']=='rejected' and r['errors']>=1
            r2=store.store(data,'renamed.xlsx');assert r2['duplicate'] and r2['job_id']==r['job_id']
            d=store.details(r['job_id'],'issues',0,200);assert any(x['cell']=='G2' for x in d['rows'])
            assert conn.execute(select(func.count()).select_from(s.measurement)).scalar_one()==before
            assert len(list(tmp_path.iterdir()))==1
        finally:tx.rollback()

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_v04_safe_deletion_and_raw_retention(monkeypatch):
    from contextlib import contextmanager
    from app.core import maintenance
    from hashlib import sha256
    token=uuid.uuid4().hex;digest=sha256(token.encode()).hexdigest()
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):yield conn
        monkeypatch.setattr(maintenance,'engine',lambda:Proxy())
        def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
        try:
            org=add(s.organization,name=token);field=add(s.field,organization_id=org,name=token)
            with pytest.raises(IntegrityError):
                with conn.begin_nested():maintenance.delete_empty('organization',org)
            assert maintenance.delete_empty('field',field)['ok']
            assert maintenance.delete_empty('organization',org)['ok']
            d=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=digest+'.xlsx')
            u=add(s.document_upload,document_id=d,original_name='test.xlsx');j=add(s.import_job,upload_id=u,status='validated')
            conn.execute(insert(s.job_assignment).values(job_id=j,purpose='auto',confirmed=False))
            add(s.candidate,job_id=j,target='summary',value={'candidates':0},status='review')
            add(s.issue,job_id=j,severity='warning',code='test',message='test')
            assert maintenance.delete_job(j)['ok']
            assert conn.execute(select(s.import_job.c.id).where(s.import_job.c.id==j)).first() is None
            assert conn.execute(select(s.document.c.id).where(s.document.c.id==d)).scalar_one()==d
            assert conn.execute(select(s.document_upload.c.id).where(s.document_upload.c.id==u)).scalar_one()==u
            published=add(s.import_job,upload_id=u,status='published')
            with pytest.raises(ValueError):maintenance.delete_job(published)
            assert conn.execute(select(s.import_job.c.id).where(s.import_job.c.id==published)).scalar_one()==published
        finally:tx.rollback()

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_v041_notes_and_report_detach(monkeypatch):
    from contextlib import contextmanager
    from hashlib import sha256
    from app.core import service,maintenance
    token=uuid.uuid4().hex;digest=sha256(token.encode()).hexdigest()
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):yield conn
        monkeypatch.setattr(service,'engine',lambda:Proxy())
        monkeypatch.setattr(maintenance,'engine',lambda:Proxy())
        def add(t,**kw):return conn.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
        try:
            org=add(s.organization,name=token);field=add(s.field,organization_id=org,name=token);well=add(s.well,field_id=field,number='001')
            op=add(s.frac_operation,well_id=well,operation_key='1')
            assert service.save_note('well',well,'description','Тест')['ok']
            assert service.save_note('well',well,'operations_description','Операции')['ok']
            assert service.save_note('operation',op,'description','ГРП')['ok']
            assert conn.execute(select(s.well.c.description).where(s.well.c.id==well)).scalar_one()=='Тест'
            report=add(s.lab_report,well_id=well,report_number='103'); other=add(s.lab_report,well_id=well,report_number='104')
            d=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=digest+'.xlsx')
            u=add(s.document_upload,document_id=d,original_name='test.xlsx');job=add(s.import_job,upload_id=u,status='validated')
            conn.execute(insert(s.job_assignment).values(job_id=job,report_id=report,purpose='sst',confirmed=True))
            add(s.candidate,job_id=job,target='summary',value={'candidates':0},status='review')
            assert maintenance.delete_report(report)['detached']==1
            assert conn.execute(select(s.lab_report.c.id).where(s.lab_report.c.id==report)).first() is None
            assert conn.execute(select(s.lab_report.c.id).where(s.lab_report.c.id==other)).scalar_one()==other
            assert conn.execute(select(s.job_assignment.c.report_id,s.job_assignment.c.confirmed).where(s.job_assignment.c.job_id==job)).one()==(None,False)
            assert conn.execute(select(s.import_job.c.id).where(s.import_job.c.id==job)).scalar_one()==job
            published=add(s.import_job,upload_id=u,status='published')
            conn.execute(insert(s.job_assignment).values(job_id=published,report_id=other,purpose='sst',confirmed=True))
            with pytest.raises(ValueError):maintenance.delete_report(other)
            assert conn.execute(select(s.job_assignment.c.report_id).where(s.job_assignment.c.job_id==published)).scalar_one()==other
        finally:tx.rollback()
