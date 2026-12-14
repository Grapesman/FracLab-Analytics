"""Deletion removes unshared managed bytes only after DB commit; never touch a real user's files."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from datetime import date
import pytest
from sqlalchemy import insert, select, delete, update
from app.core import schema as s, scoped_delete as d, original_cleanup as cleanup
from test_v068 import sqlite_conn, fixture


def test_scoped_cleanup_of_unshared_original(sqlite_conn):
    c=sqlite_conn
    def add(t, **v):
        return c.execute(insert(t).values(**v).returning(t.c.id)).scalar_one()
    digest=sha256(b'demo').hexdigest();key=digest+'.xlsx'
    doc=add(s.document,sha256=digest,byte_size=4,format='xlsx',storage_key=key)
    u=add(s.document_upload,document_id=doc,original_name='test.xlsx')
    ref=add(s.source_reference,document_id=doc,sheet='Sheet',cell='A1')
    j=add(s.import_job,upload_id=u,status='validated')
    add(s.candidate,job_id=j,source_id=ref,target='water',value={'values':{'v':1}},status='candidate')
    plan=d.plan(c,'upload',j)[0]
    result=d.execute(c,'upload',j,plan['token'])
    assert result['_purge_keys']==[key]
    for t,i in ((s.document,doc),(s.document_upload,u),(s.source_reference,ref),(s.import_job,j)):
        assert c.execute(select(t.c.id).where(t.c.id==i)).first() is None


def test_shared_original_and_core_source_are_protected(sqlite_conn):
    c=sqlite_conn;a,b,doc,u,job,other,journal,candidate=fixture(c)
    plan=d.plan(c,'organization',a[0])[0]
    assert d.execute(c,'organization',a[0],plan['token'])['_purge_keys']==[]
    assert c.execute(select(s.document.c.id).where(s.document.c.id==doc)).first()
    # Even after removing import jobs, a CORE record referencing an original cell protects it.
    for j in (other,journal):
        plan=d.plan(c,'upload',j)[0]
        if j==journal:
            ref=c.execute(insert(s.source_reference).values(document_id=doc,sheet='S',cell='A1').returning(s.source_reference.c.id)).scalar_one()
            c.execute(insert(s.lab_result).values(report_id=b[4],parameter_code='x',source_id=ref))
        assert d.execute(c,'upload',j,plan['token'])['_purge_keys']==[]
    assert c.execute(select(s.document.c.id).where(s.document.c.id==doc)).first()


def test_unlink_guard_preserves_live_and_unmanaged(tmp_path,monkeypatch):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    dead='a'*64+'.xlsx';live='b'*64+'.pdf';old='c'*64+'.xls';link='d'*64+'.xlsx'
    for key in (dead,live,old,'personal.xlsx'):(tmp_path/key).write_bytes(b'test')
    (tmp_path/'.maintenance-backups').mkdir();(tmp_path/'.maintenance-backups'/'backup.dump').write_bytes(b'dump')
    (tmp_path/link).symlink_to(tmp_path/'personal.xlsx')
    calls=[]
    class Conn:
        def execute(self,stmt):
            calls.append(str(stmt))
            class Rows:
                def scalars(self):return [live]
            return Rows()
    class Engine:
        @contextmanager
        def begin(self):yield Conn()
    get=lambda:Engine()
    assert cleanup.remove_files([dead,live],get_engine=get) is None
    assert not (tmp_path/dead).exists() and (tmp_path/live).exists() and (tmp_path/old).exists()
    assert calls[1]=='LOCK TABLE raw.document IN SHARE MODE'
    assert cleanup.remove_files(all_managed=True,get_engine=get)==cleanup.WARNING # managed symlink is rejected
    assert not (tmp_path/old).exists() and (tmp_path/live).exists() and (tmp_path/link).is_symlink()
    assert (tmp_path/'personal.xlsx').read_bytes()==b'test' and (tmp_path/'.maintenance-backups'/'backup.dump').exists()


def test_cleanup_migration_grants(monkeypatch):
    import runpy,alembic.op
    sql=[];monkeypatch.setattr(alembic.op,'execute',sql.append)
    m=runpy.run_path(str(Path(__file__).parents[1]/'alembic/versions/0012_original_cleanup.py'))
    assert m['down_revision']=='0011'
    m['upgrade']();assert sql==['GRANT DELETE ON raw.source_reference, raw.document_upload, raw.document TO grp_app']


def test_shared_bytes_distinct_uploads(sqlite_conn):
    c=sqlite_conn
    def add(t, **v):return c.execute(insert(t).values(**v).returning(t.c.id)).scalar_one()
    digest=sha256(b'shared').hexdigest();key=digest+'.xlsx'
    doc=add(s.document,sha256=digest,byte_size=6,format='xlsx',storage_key=key)
    a=add(s.document_upload,document_id=doc,original_name='a.xlsx');b=add(s.document_upload,document_id=doc,original_name='b.xlsx')
    j1=add(s.import_job,upload_id=a,status='validated');j2=add(s.import_job,upload_id=b,status='validated')
    p=d.plan(c,'upload',j1)[0];assert d.execute(c,'upload',j1,p['token'])['_purge_keys']==[]
    assert c.execute(select(s.document_upload.c.id).where(s.document_upload.c.id==a)).first() is None
    assert c.execute(select(s.document.c.id).where(s.document.c.id==doc)).first()
    p=d.plan(c,'upload',j2)[0];assert d.execute(c,'upload',j2,p['token'])['_purge_keys']==[key]


@pytest.mark.skipif(__import__('os').getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_original_purge_postgres():
    from app.core.db import engine
    import uuid
    from sqlalchemy import text
    with engine().connect() as c:
        tx=c.begin()
        try:
            c.execute(text('LOCK TABLE '+d.dm.TABLE_NAMES+' IN SHARE ROW EXCLUSIVE MODE'))
            digest=sha256(uuid.uuid4().bytes).hexdigest();key=digest+'.xlsx'
            def add(t, **v):return c.execute(insert(t).values(**v).returning(t.c.id)).scalar_one()
            doc=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=key)
            up=add(s.document_upload,document_id=doc,original_name='synthetic.xlsx')
            j=add(s.import_job,upload_id=up,status='validated')
            ref=add(s.source_reference,document_id=doc,sheet='Sheet',cell='A1')
            add(s.candidate,job_id=j,source_id=ref,target='water',value={'values':{'v':1}},status='candidate')
            plan=d.plan(c,'upload',j)[0];assert d.execute(c,'upload',j,plan['token'])['_purge_keys']==[key]
            assert c.execute(select(s.document.c.id).where(s.document.c.id==doc)).first() is None
        finally:tx.rollback()
