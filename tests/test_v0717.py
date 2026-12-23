from io import BytesIO
from zipfile import ZipFile
from datetime import date
import os
import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.core import extended_demo as ex, extended_charts as ec, stage_templates as st, bundle_import as bundle, schema as s, scoped_delete
from app.core.db import engine

def test_new_bundle_and_normalized_input_tables():
    raw=ex.archive()
    with ZipFile(BytesIO(raw)) as z:
        assert z.testzip() is None
        files=[UploadFile(filename=n,file=BytesIO(z.read(n))) for n in z.namelist() if n.startswith('files/')]
    edition,items=bundle.validate_package(files)
    assert edition==ex.EDITION and len(items)==62
    for f in items:
        if f['kind']=='operation' and f['filename'].endswith('.xlsx'):
            ds=st.parse(f['data'],f['section'],ex.CONTEXT)
            assert ds['version']==st.VERSION and ds['measurement_date']
            assert not ds['warnings']
            assert all(len(t['rows'])>=10 or t['name']=='Статистика стадий' for t in ds['tables'])
    old=st.demo_sources()
    assert len(old)==46
    assert st.parse(next(f['data'] for f in old if f['section']=='main' and f['filename'].endswith('.xlsx')),'main')['version']==st.V3_VERSION

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_ui_bundle_endpoint_and_all_charts(monkeypatch):
    # Use a unique isolated test organization, not the user's persistent DEMO branch.
    from uuid import uuid4
    monkeypatch.setitem(ex.CONTEXT,'organization','ДЕМО · FracLab test '+uuid4().hex)
    c=TestClient(app)
    raw=ex.archive()
    request={'files':('077.zip',raw)}
    assert c.post('/api/workflow/bundle/check',files=request).json()['total']==62
    loaded=c.post('/api/workflow/bundle/load',files=request)
    assert loaded.status_code==200,loaded.text
    j=loaded.json()
    with engine().connect() as con:org=con.scalar(select(s.organization.c.id).where(s.organization.c.name==ex.CONTEXT['organization']))
    try:
        assert j['ok'] and j['loaded']==62
        well,op=j['well_id'],j['operation_id']
        for k in ec.KINDS|{'season','mineral_hydration','hydration','temperature','sst','stability','rcp','custom','breakdown'}:
            req={'kind':k,'well_id':well,'operation_id':op,'x':'elapsed_min','y':'viscosity_mpas','threshold':600,'hold':5,'shear':100}
            r=c.post('/api/charts',json=req)
            assert r.status_code==200,(k,r.text)
            assert r.json()['curves'],k
        for kind in ('hydration','main_pump','water_season'):
            r=c.post('/api/charts',json={'kind':kind,'well_id':well,'operation_id':op}).json()
            assert any(x.get('history') for x in r['curves']),kind
        r=c.post('/api/charts',json={'kind':'hydration','well_id':well,'report_id':j['report_id']}).json()
        assert r['curves'] and not any(x.get('history') for x in r['curves'])
        assert c.post('/api/charts',json={'kind':'main_pump','well_id':well,'date_from':'2026-01-08','date_to':'2026-01-09'}).json()['curves']
        assert c.post('/api/charts',json={'kind':'water_season','date_from':'2026-12-01','date_to':'2026-01-01'}).status_code==422
    finally:
        if org:scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
