"""Well description text and structured rows: validation and persistence."""
from contextlib import contextmanager
import os,uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.core import service as svc,schema as s


def test_legacy_and_table_validation():
    assert svc.combined_well_description('Скважина','Операция')=='Скважина\n\nПроведённые операции ГРП:\nОперация'
    assert svc.combined_well_description(None,None)==''
    assert svc.normalize_description_rows([{'parameter':' Глубина ','value':' 2500 ','unit':' м '},{'parameter':'','value':'','unit':''}])==[{'parameter':'Глубина','value':'2500','unit':'м'}]
    with pytest.raises(ValueError):svc.normalize_description_rows([{'parameter':'','value':'4','unit':''}])
    with pytest.raises(ValueError):svc.normalize_description_rows([{'parameter':'a','value':'x','unit':''}]*101)


def test_well_description_api(monkeypatch):
    calls=[]
    def save(well_id,**kw):calls.append((well_id,kw));return {'ok':True,'description':kw['description'],'operations_description':None,'description_rows':kw['rows']}
    monkeypatch.setattr(svc,'save_well_description',save)
    client=TestClient(app);data={'description':'Текст','rows':[{'parameter':'Длина','value':'10','unit':'м'}],'previous_description':'Старое','previous_rows':[]}
    assert client.put('/api/wells/5/description',json=data).json()['description_rows']==data['rows']
    assert calls==[(5,data)]
    assert client.put('/api/wells/5/description',json={**data,'rows':data['rows']*101}).status_code==422
    assert client.put('/api/wells/5/description',json={**data,'description':'x'*50001}).status_code==422


def test_save_description_transaction(monkeypatch):
    old={'description':'Старое','operations_description':'ГРП','description_rows':[]};queries=[];audits=[]
    class Result:
        def mappings(self):return self
        def first(self):return old
    class Conn:
        def execute(self,q):queries.append(q);return Result()
    class Proxy:
        @contextmanager
        def begin(self):yield Conn()
    monkeypatch.setattr(svc,'engine',lambda:Proxy());monkeypatch.setattr(svc,'_audit',lambda *args:audits.append(args))
    with pytest.raises(ValueError,match='изменилось'):svc.save_well_description(5,'новое',[],'wrong',[])
    assert len(queries)==1 and not audits
    text=svc.combined_well_description(old['description'],old['operations_description']);rows=[{'parameter':'P','value':'V','unit':''}]
    result=svc.save_well_description(5,text,rows,text,[])
    assert result=={'ok':True,'description':text,'operations_description':None,'description_rows':rows}
    assert len(queries)==3 and queries[-1].is_update and len(audits)==1
    assert audits[0][-1]['before']==old


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_description_postgres(monkeypatch):
    from app.core.db import engine
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):
                with conn.begin_nested():yield conn
        monkeypatch.setattr(svc,'engine',lambda:Proxy())
        try:
            ids=svc.write_hierarchy(conn,svc.prepare_hierarchy(organization='TEST-'+uuid.uuid4().hex,field='F',well='1',pad='2'))
            wid=ids['well']['id'];svc.save_note('well',wid,'description','Скважина');svc.save_note('well',wid,'operations_description','Операция')
            combined=svc.combined_well_description('Скважина','Операция');rows=[{'parameter':'Глубина','value':'2500','unit':'м'}]
            svc.save_well_description(wid,combined,rows,combined,[])
            row=conn.execute(select(s.well).where(s.well.c.id==wid)).mappings().one()
            assert row['description']==combined and row['operations_description'] is None and row['description_rows']==rows
        finally:tx.rollback()


def test_description_additive_migration(monkeypatch):
    import alembic.op,runpy
    from pathlib import Path
    sql=[];monkeypatch.setattr(alembic.op,'execute',sql.append)
    m=runpy.run_path(str(Path(__file__).parents[1]/'alembic/versions/0013_well_description_rows.py'))
    assert m['down_revision']=='0012'
    m['upgrade']()
    assert len(sql)==2 and 'ADD COLUMN description_rows JSONB' in sql[0] and 'GRANT UPDATE (description_rows)' in sql[1]
