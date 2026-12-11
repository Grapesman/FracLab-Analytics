from fastapi.testclient import TestClient
from app.main import app
from app.core import service
from sqlalchemy.exc import OperationalError
import pytest

client=TestClient(app)

def test_home():
    r=client.get('/'); assert r.status_code==200
    assert 'СТРУКТУРА БАЗЫ' in r.text and 'Создать объект' in r.text
    assert client.get('/static/app.js').status_code==200

def test_health(monkeypatch):
    monkeypatch.setattr(service,'check_health',lambda:True)
    assert client.get('/health').json()['status']=='ok'
    def fail(): raise OperationalError('test',{},Exception('offline'))
    monkeypatch.setattr(service,'check_health',fail)
    assert client.get('/health').status_code==503

def test_create(monkeypatch):
    called=[]
    def create(**kw): called.append(kw); return 42
    monkeypatch.setattr(service,'create_object',create)
    assert client.post('/api/objects',json={'kind':'well','name':'005A','parent_id':2}).json()=={'id':42}
    assert called[0]['name']=='005A'
    assert client.post('/api/objects',json={'kind':'well','name':'1','parent_id':0}).status_code==422

def test_tree(monkeypatch):
    payload={'objects':{'well':[{'id':1,'number':'001'}]},'counts':{'journal':0}}
    monkeypatch.setattr(service,'read_tree',lambda:payload)
    assert client.get('/api/tree').json()==payload

def test_link(monkeypatch):
    captured=[]
    monkeypatch.setattr(service,'link_report',lambda a,b:captured.append((a,b)))
    assert client.put('/api/reports/1/operation',json={'operation_id':None}).status_code==200
    assert captured==[(1,None)]

def test_input():
    with pytest.raises(ValueError):service.clean(' ')
    assert service.clean(' 001A ')=='001A'
    assert service.clean('',False) is None

def test_host():
    assert client.get('/',headers={'Host':'external.example'}).status_code==400


def test_hierarchy_api(monkeypatch):
    seen=[]
    def create(**kw):
        seen.append(kw)
        return {'well':{'id':11,'status':'created'}}
    monkeypatch.setattr(service,'create_hierarchy',create)
    payload={'organization':'Демо-ДО','field':'Демо-месторождение','well':'005A','pad':'01','report_number':'103','report_date':'2026-06-06','formation_temp_c':90}
    r=client.post('/api/hierarchy',json=payload)
    assert r.status_code==201 and r.json()['objects']['well']['id']==11
    assert seen[0]['well']=='005A' and seen[0]['pad']=='01' and seen[0]['report_date'].isoformat()=='2026-06-06'
    assert client.post('/api/hierarchy',json={**payload,'formation_temp_c':'NaN'}).status_code==422
    assert client.post('/api/hierarchy',json={'organization':'Демо-ДО','field':'Демо-месторождение'}).status_code==422


def test_hierarchy_validation():
    base={'organization':'  Демо-ДО ','field':'Демо-месторождение','well':'005A'}
    assert service.prepare_hierarchy(**base)['organization']=='Демо-ДО'
    assert service.prepare_hierarchy(**base)['report_number'] is None
    for kw in [{'report_date':'2026-06-06'},{'formation_temp_c':90},{'operation_date':'2026-06-06'},{'well':' '},{'report_number':'103','formation_temp_c':float('inf')}]:
        with pytest.raises(ValueError):service.prepare_hierarchy(**{**base,**kw})


def test_hierarchy_conflict_api(monkeypatch):
    def fail(**kw):raise ValueError('Куст уже указан')
    monkeypatch.setattr(service,'create_hierarchy',fail)
    r=client.post('/api/hierarchy',json={'organization':'А','field':'Б','well':'1'})
    assert r.status_code==422 and r.json()['detail']=='Куст уже указан'
