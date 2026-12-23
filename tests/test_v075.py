from io import BytesIO
from uuid import uuid4
import os
import pytest
from openpyxl import load_workbook
from fastapi.testclient import TestClient
from app.core import stage_templates as st,service,scoped_delete
from app.main import app

def test_v3_materials_and_design_and_comparison():
    table=st.SECTIONS['water'][2]
    assert {'Пески и проппанты','Антиседиментационные добавки','Паспорта материалов','Испытания материалов'}<=set(table)
    assert 'Инклинометрия' in st.SECTIONS['design'][2]
    assert {'Компоновка','Хвостовик','Пакерный лист'}<=set(st.SECTIONS['design'][2])
    assert 'Компоновка' in st.SECTIONS['equipment'][2]
    assert list(st.SECTIONS)[-1]=='comparison'
    for old in (st.LEGACY_VERSION,st.V2_VERSION):
        assert 'Пески и проппанты' not in st.SCHEMAS[old]['water'][2]
        raw=st.book('water',st.DEMO,True,version=old)[1]
        assert st.parse(raw,'water',st.DEMO)['version']==old
    raw=st.book('water',st.DEMO,True)[1]
    w=load_workbook(BytesIO(raw))
    w['Испытания материалов']['G2']='ДЕМО-требование'
    w['Испытания материалов']['H2']=None
    w['Пески и проппанты']['K2']=-1
    buf=BytesIO();w.save(buf)
    d=st.parse(buf.getvalue(),'water',st.DEMO)
    assert d['version']==st.VERSION
    assert {i['code'] for i in d['warnings']}=={'missing_requirement_source','negative_quantity'}
    assert d['row_count']==70
    assert st.parse(st.book('comparison',st.DEMO,True)[1],'comparison',st.DEMO)['row_count']==30

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_operation_check_and_material_roundtrip(monkeypatch,tmp_path):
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
        name,payload=st.book('water',ctx,True)
        data={'section':'water','stage':1,'leaf':'Пески и проппанты'}
        def post(suffix='',**kw):
            return c.post(path+'/files'+suffix,data={**data,**kw},files={'file':(name,payload)})
        before=c.get('/api/tree').json()['objects']['stage_files']
        r=post('/check');assert r.status_code==200,r.text
        check=r.json();assert check['structured'] and check['tables']['Пески и проппанты']['rows']==10
        assert post('/check',stage=2).status_code==422
        assert post('/check',section='design').status_code==422
        assert c.get('/api/tree').json()['objects']['stage_files']==before
        assert not list(tmp_path.iterdir())
        r=post();assert r.status_code==200,r.text
        key=r.json()['id']
        r=c.get(f'/api/stage-files/{key}/dataset/table',params={'sheet':'Пески и проппанты'})
        assert r.status_code==200 and r.json()['total']==10
        assert c.get(f'/api/stage-files/{key}').content==payload
        assert post().json()['duplicate']
        original=st.demo_pdf('Demo material passport')
        r=c.post(path+'/files/check',data={**data,'leaf':'Паспорта материалов'},files={'file':('passport.pdf',original)})
        assert r.status_code==200 and not r.json()['structured']
        old_name,old_raw=st.book('equipment',ctx,True,version=st.V2_VERSION)
        r=c.post(path+'/files',data={'section':'equipment','stage':1},files={'file':(old_name,old_raw)})
        assert r.status_code==200 and r.json()['structured']
        tree=c.get('/api/tree').json()
        assert any(x['key']=='Инклинометрия' for x in tree['workflow_leaves']['design'])
        assert any(x['key']=='Пакерный лист' for x in tree['workflow_leaves']['equipment'])
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
    assert not list(tmp_path.iterdir())
