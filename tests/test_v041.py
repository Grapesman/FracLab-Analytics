from fastapi.testclient import TestClient
from app.main import app
from app.core import charts, service, maintenance
from app.imports import review
from pathlib import Path
import runpy
import pytest
from sqlalchemy.exc import IntegrityError


def test_all_points_no_truncation():
    rows=[{'row':i+2,'values':{'elapsed_min':i/10,'viscosity_mpas':100+i,'sample_temp_c':90,'shear_rate_s_inv':100}} for i in range(2203)]
    series=dict(job_id=8,target='grace_detail',sheet='Data',label='',rows=rows,purpose='stability',report_id=1,report_number='103',well='9001',field='Test',original_name='test.xlsx')
    d={'series':[series],'water':[],'notes':[]}
    result=charts.build(d,'stability')
    assert len(result['curves'][0]['points'])==2203
    assert result['curves'][0]['points'][-1]==[220.2,2302,2204]
    series['purpose']='hydration'
    assert len(charts.build(d,'hydration')['curves'][0]['points'])==2203


def test_note_api_and_delete_dispatch(monkeypatch):
    notes=[]; deleted=[]
    monkeypatch.setattr(service,'save_note',lambda kind,id,field,value:notes.append((kind,id,field,value)) or {'ok':True})
    monkeypatch.setattr(maintenance,'delete_report',lambda id:deleted.append(id) or {'ok':True,'detached':0})
    c=TestClient(app)
    assert c.put('/api/objects/well/1/note',json={'field':'description','value':'Текст'}).status_code==200
    assert notes==[('well',1,'description','Текст')]
    assert c.put('/api/objects/well/1/note',json={'field':'other','value':'x'}).status_code==422
    assert c.post('/api/objects/report/1/delete',json={'confirmation':'yes'}).status_code==422
    assert not deleted
    assert c.post('/api/objects/report/1/delete',json={'confirmation':'УДАЛИТЬ'}).json()['ok']
    assert deleted==[1]


def test_note_fields_and_migration(monkeypatch):
    assert ('well','operations_description') in service.NOTE_FIELDS
    with pytest.raises(ValueError):service.save_note('report',1,'description','x')
    with pytest.raises(ValueError):service.save_note('well',1,'description','a'*20001)
    import alembic.op
    sql=[];monkeypatch.setattr(alembic.op,'execute',sql.append)
    m=runpy.run_path(str(Path(__file__).parents[1]/'alembic/versions/0006_notes.py'))
    assert m['down_revision']=='0005'
    m['upgrade']();assert len(sql)==4 and all('ALTER TABLE' in q or 'GRANT UPDATE' in q for q in sql)
