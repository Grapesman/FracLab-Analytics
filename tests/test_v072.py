from io import BytesIO
from datetime import date
from zipfile import ZipFile
from uuid import uuid4
import os
import pytest
from openpyxl import Workbook,load_workbook
from fastapi.testclient import TestClient
from app.core import stage_templates as st,service,scoped_delete,water_registry,schema as s
from app.core.db import engine
from app.imports import validate
from app.main import app
from sqlalchemy import select,func

def changed(raw,edit):
    w=load_workbook(BytesIO(raw));edit(w);b=BytesIO();w.save(b);return b.getvalue()

def test_every_demo_template_and_lab_package():
    pack=ZipFile(BytesIO(st.demo_zip()))
    assert pack.testzip() is None
    assert len(pack.namelist())==48
    for section in st.SECTIONS:
        raw=st.book(section,st.DEMO,True)[1]
        d=st.parse(raw,section,st.DEMO)
        assert d['synthetic'] and d['row_count']>0
        assert d['row_count']==sum(len(t['rows']) for t in d['tables'])
        assert all(r['row']>=2 for t in d['tables'] for r in t['rows'])
        with pytest.raises(ValueError,match='пуст'):
            st.parse(st.book(section,st.DEMO)[1],section,st.DEMO)
    assert len(water_registry.parse(pack.read('00_water/demo_water_history.xlsx')))==10
    for name in pack.namelist():
        if name.startswith('01_lab/') and name.endswith('.xlsx'):
            r=validate.analyze(pack.read(name))
            assert r.candidates, name
            assert not [i for i in r.issues if i['severity']=='error'],(name,r.issues)

def test_reject_invalid_workbooks_and_graph_channels():
    raw=st.book('main',st.DEMO,True)[1]
    with pytest.raises(ValueError,match='другому разделу'):st.parse(raw,'mini')
    with pytest.raises(ValueError,match='Стадия'):st.parse(raw,'main',{**st.DEMO,'stage':2})
    with pytest.raises(ValueError,match='формулы'):st.parse(changed(raw,lambda w:setattr(w['Измерения']['B2'],'value','=1+1')),'main')
    with pytest.raises(ValueError,match='возрастать'):st.parse(changed(raw,lambda w:setattr(w['Измерения']['A3'],'value',0)),'main')
    with pytest.raises(ValueError,match='ДЕМО'):st.parse(changed(raw,lambda w:setattr(w['Паспорт']['B4'],'value','REAL')),'main')
    with pytest.raises(ValueError,match='Заголовки'):st.parse(changed(raw,lambda w:setattr(w['Измерения']['A1'],'value','Время, сек')),'main')
    d=st.parse(raw,'main')
    assert st.chart(d,'Измерения',1)['curves'][0]['points'][0]==[0,380,2]
    with pytest.raises(ValueError):st.chart(d,'Сводка',1)
    w=Workbook();w.active.append(['Original vendor file'])
    b=BytesIO();w.save(b);assert st.parse(b.getvalue(),'main') is None

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_operation_dataset_roundtrip_and_cleanup(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    ctx={**st.DEMO,'organization':'ДЕМО '+str(uuid4())}
    org=service.create_object('organization',ctx['organization'])
    c=TestClient(app)
    try:
        field=service.create_object('field',ctx['field'],org)
        well=service.create_object('well',ctx['well'],field,pad=ctx['pad'])
        op=service.create_object('operation',ctx['operation'],well)
        path=f'/api/wells/{well}/operations/{op}'
        assert c.post(path+'/stages',json={'number':1}).status_code==200
        w=c.get(path+'/template',params={'stage':1,'section':'main'})
        assert w.status_code==200 and load_workbook(BytesIO(w.content))['Паспорт']['B8'].value=='СИНТЕТИЧЕСКИЕ'
        for section in st.SECTIONS:
            name,payload=st.book(section,ctx,True)
            put=lambda stage,sec:c.post(path+'/files',data=dict(stage=stage,section=sec),files={'file':(name,payload)})
            assert put(2,section).status_code==422
            r=put(1,section);assert r.status_code==200,r.text
            j=r.json();assert j['structured'] and j['synthetic'] and not j['duplicate']
            key=j['id'];assert put(1,section).json()['duplicate']
            response=c.get(f'/api/stage-files/{key}/dataset');assert response.status_code==200
            assert response.json()['row_count']==j['rows']
            assert c.get(f'/api/stage-files/{key}').content==payload
            if section=='main':
                chart=c.get(f'/api/stage-files/{key}/dataset/chart',params={'sheet':'Измерения','channel':1})
                assert chart.status_code==200 and len(chart.json()['curves'][0]['points'])==21
        files=[f for f in c.get('/api/tree').json()['objects']['stage_files'] if f['operation_id']==op]
        assert len(files)==len(st.SECTIONS) and all(f['dataset_rows'] and f['dataset_synthetic'] for f in files)
        # Native vendor workbook remains original, never silently normalized.
        w=Workbook();w.active.append(['Original']);b=BytesIO();w.save(b)
        r=c.post(path+'/files',data={'stage':1,'section':'field'},files={'file':('vendor.xlsx',b.getvalue())})
        assert r.status_code==200 and not r.json()['structured']
        assert c.get(f"/api/stage-files/{r.json()['id']}/dataset").status_code==404
        preview=scoped_delete.preview('organization',org)
        assert any(x['count']==len(st.SECTIONS) and 'STAGING' in x['label'] for x in preview['groups'])
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
    assert not list(tmp_path.iterdir())
