"""Unified creation: existing well IDs, validation, and no duplicate ancestors."""
from datetime import date
from contextlib import contextmanager
import os, uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.core import service as svc, schema as s


def test_report_for_existing_well_api(monkeypatch):
    seen=[]
    monkeypatch.setattr(svc,'create_report_for_well',lambda **kw:seen.append(kw) or {'id':44,'status':'created'})
    c=TestClient(app);base={'well_id':5,'report_number':'DEMO-01','report_date':'2024-02-10'}
    for key in base:
        assert c.post('/api/reports/for-well',json={k:v for k,v in base.items() if k!=key}).status_code==422
    for changes in [{'well_id':0},{'report_date':'bad'},{'formation_temp_c':-274},{'report_number':''}]:
        assert c.post('/api/reports/for-well',json={**base,**changes}).status_code==422
    assert not seen
    assert c.post('/api/reports/for-well',json=base).json()=={'id':44,'status':'created'}
    assert seen==[{**base,'report_date':date(2024,2,10),'formation_temp_c':89}]


def test_report_for_existing_well_service(monkeypatch):
    class Result:
        def __init__(self,value):self.value=value
        def scalar_one_or_none(self):return self.value
    class Conn:
        value=5
        def execute(self,stmt):
            assert stmt.is_select and stmt.get_final_froms()==[s.well]
            return Result(self.value)
    conn=Conn()
    class Engine:
        @contextmanager
        def begin(self):yield conn
    monkeypatch.setattr(svc,'engine',lambda:Engine())
    seen=[]
    monkeypatch.setattr(svc,'_resolve',lambda *a:seen.append(a) or {'id':42,'status':'created'})
    assert svc.create_report_for_well(5,' 001A ',date(2024,2,10))['id']==42
    assert seen==[(conn,'report',{'well_id':5,'report_number':'001A','report_date':date(2024,2,10),'revision_no':1},{'formation_temp_c':89})]
    conn.value=None
    with pytest.raises(ValueError,match='скважина не найдена'):svc.create_report_for_well(5,'2',date(2024,2,10))
    with pytest.raises(ValueError):svc.create_report_for_well(5,' ',date(2024,2,10))
    assert len(seen)==1


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_existing_well_report_postgres(monkeypatch):
    from app.core.db import engine
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):
                with conn.begin_nested():yield conn
        monkeypatch.setattr(svc,'engine',lambda:Proxy())
        try:
            name='TEST-'+uuid.uuid4().hex
            ids=svc.write_hierarchy(conn,svc.prepare_hierarchy(organization=name,field='F',well='001A'))
            wid=ids['well']['id']; d=date(2024,2,10)
            first=svc.create_report_for_well(wid,'90',d); again=svc.create_report_for_well(wid,'90',d)
            assert first['status']=='created' and again=={'id':first['id'],'status':'reused'}
            second=svc.create_report_for_well(wid,'90',date(2024,7,24),90)
            assert second['id']!=first['id']
            with pytest.raises(ValueError):svc.create_report_for_well(wid,'90',d,91)
            rows=conn.execute(select(s.lab_report).where(s.lab_report.c.well_id==wid)).mappings().all()
            assert len(rows)==2 and {r['formation_temp_c'] for r in rows}=={89,90}
            assert conn.execute(select(s.well.c.pad).where(s.well.c.id==wid)).scalar_one() is None
        finally:tx.rollback()
