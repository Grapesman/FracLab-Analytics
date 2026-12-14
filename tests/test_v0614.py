"""Atomic progressive hierarchy creation, including server-side ancestry validation."""
from contextlib import contextmanager
from datetime import date
import os, uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.core import service as svc, schema as s


def test_chain_endpoint(monkeypatch):
    seen=[]
    monkeypatch.setattr(svc,'create_chain',lambda **kw:seen.append(kw) or {'organization':{'id':7,'status':'created'}})
    client=TestClient(app)
    assert client.post('/api/objects/chain',json={'organization':{'name':'A'}}).status_code==201
    assert seen[-1]['organization']=={'name':'A','id':None}
    assert client.post('/api/objects/chain',json={'organization':{'id':0}}).status_code==422
    assert client.post('/api/objects/chain',json={'organization':{'id':7},'report':{'report_number':'A','report_date':'bad'}}).status_code==422
    assert len(seen)==1


def test_chain_transaction_and_parent(monkeypatch):
    class Result:
        def __init__(self,value):self.value=value
        def scalar_one_or_none(self):return self.value
    class Conn:
        def execute(self,stmt):
            assert stmt.is_select and stmt._for_update_arg is not None
            args=stmt.compile().params
            assert args=={'id_1':5,'organization_id_1':2}
            return Result(self.found)
    conn=Conn();conn.found=5;events=[];seen=[]
    class Engine:
        @contextmanager
        def begin(self):
            events.append('begin')
            try:yield conn
            except Exception:events.append('rollback');raise
            else:events.append('commit')
    monkeypatch.setattr(svc,'engine',lambda:Engine())
    def resolve(c,k,identity,optional=None):
        assert c is conn
        seen.append((k,identity,optional))
        return {'id':{'organization':2,'well':6,'report':7}[k],'status':'created'}
    monkeypatch.setattr(svc,'_resolve',resolve)
    args=dict(organization={'name':' A '},field={'id':5},well={'name':'007','pad':''},report={'report_number':'90','report_date':date(2024,7,23),'formation_temp_c':89})
    result=svc.create_chain(**args)
    assert result['report']['id']==7 and result['field']['status']=='reused'
    assert seen==[('organization',{'name':'A'},None),('well',{'field_id':5,'number':'007'},{'pad':None}),('report',{'well_id':6,'report_number':'90','report_date':date(2024,7,23),'revision_no':1},{'formation_temp_c':89})]
    assert events==['begin','commit']
    conn.found=None
    with pytest.raises(ValueError,match='выбранной ветке'):svc.create_chain(**args)
    assert events[-2:]==['begin','rollback']
    for invalid in [dict(organization={'id':1,'name':'A'}),dict(organization={'name':' '}),dict(organization={'name':'A'},well={'name':'X'}),dict(organization={'name':'A'},field={'name':'F'},well={'id':2,'pad':'3'})]:
        before=len(events)
        with pytest.raises(ValueError):svc.create_chain(**invalid)
        assert len(events)==before


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_chain_postgres(monkeypatch):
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
            org=svc.create_chain({'name':name})['organization']['id']
            field=svc.create_chain({'id':org},{'name':'F'})['field']['id']
            path=svc.create_chain({'id':org},{'id':field},{'name':'007'},{'report_number':'90','report_date':date(2024,7,23),'formation_temp_c':89})
            well=path['well']['id']
            assert svc.create_chain({'id':org},{'id':field},{'id':well})['well']['status']=='reused'
            with pytest.raises(ValueError):svc.create_chain({'name':name+'-new'},{'id':field})
            assert conn.execute(select(s.organization.c.id).where(s.organization.c.name==name+'-new')).scalar_one_or_none() is None
            with pytest.raises(ValueError):svc.create_chain({'id':org},{'id':field},{'id':well},{'report_number':'90','report_date':date(2024,7,23),'formation_temp_c':90})
            assert conn.execute(select(s.lab_report.c.formation_temp_c).where(s.lab_report.c.id==path['report']['id'])).scalar_one()==89
        finally:tx.rollback()
