import os
from io import BytesIO
from uuid import uuid4
import pytest
from openpyxl import Workbook
from fastapi.testclient import TestClient
from app.main import app
from app.core import requirements,water_registry,scoped_delete,service

def test_reference_catalog_and_markers():
    c=TestClient(app);r=c.get('/api/requirements');assert r.status_code==200
    j=r.json()
    assert {t['number'] for t in j['tables']}==set(range(1,10))|{None}
    assert all(len(row)==len(t['columns']) for t in j['tables'] for row in t['rows'])
    assert len(next(t for t in j['tables'] if t['number']==2)['rows'])==11
    r=next(t for t in j['markers'] if t['id']=='r90-1')
    assert [(p['x'],p['y']) for p in r['points']]==[(45,400),(90,50)]
    for kind,rule,coords in [('hydration','gel-40-45',[(3,39.5),(60,44.5)]),('stability','r90-1',[(45,400),(90,50)])]:
        data={'curves':[dict(axis='left',points=[[0,40,1]])],'notes':[]}
        with pytest.raises(ValueError):requirements.with_norm(data,kind,rule,False)
        with pytest.raises(ValueError):requirements.with_norm(data,'temperature',rule,True)
        x=requirements.with_norm(data,kind,rule,True)
        assert [tuple(c['points'][0][:2]) for c in x['curves'] if c.get('norm')]==coords
        assert all(c['mode']=='scatter' for c in x['curves'] if c.get('norm'))

def sample_water():
    w=Workbook();s=w.active;s.title='2025'
    s.append(['Допустимый диапазон'])
    s.append(water_registry.HEADERS)
    s.append(['24-001','ДО','2025-01-01','Месторождение','Источник',1,25,7,30,40,50,'<32','<0,5','>200','Лаборант',''])
    b=BytesIO();w.save(b);return b.getvalue()

def test_water_qualifiers_and_provenance():
    rows=water_registry.parse(sample_water())
    assert len(rows)==1 and rows[0]['Железо, мг/л']=='<0,5' and rows[0]['Сульфаты, мг/л']=='>200'
    assert rows[0]['Лист']=='2025' and rows[0]['Строка']==3

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_water_registry_roundtrip(monkeypatch,tmp_path):
    c=TestClient(app);monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    payload=sample_water()
    def upload():return c.post('/api/water-history',files={'file':('test.xlsx',payload)})
    assert upload().json()['count']==1
    key=next(r['id'] for r in c.get('/api/water-history').json()['files'] if r['original_name']=='test.xlsx')
    try:
        assert upload().json()['duplicate']
        assert c.get(f'/api/water-history/{key}/original').content==payload
    finally:
        scoped_delete.remove('water_registry_file',key,scoped_delete.preview('water_registry_file',key)['token'])
    assert not list(tmp_path.iterdir())

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_create_stage_before_upload():
    c=TestClient(app);org=service.create_object('organization',str(uuid4()))
    try:
        well=service.create_object('well','01',service.create_object('field','field',org))
        op=service.create_object('operation','A',well)
        path=f'/api/wells/{well}/operations/{op}/stages'
        assert c.post(path,json={'number':3}).json()=={'number':3,'duplicate':False}
        assert c.post(path,json={'number':3}).json()['duplicate']
        assert c.post(path,json={'number':0}).status_code==422
        stages=c.get('/api/tree').json()['objects']['stages']
        assert [x['number'] for x in stages if x['operation_id']==op]==[3]
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
