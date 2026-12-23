from io import BytesIO
from zipfile import ZipFile
from uuid import uuid4
import os
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.core import extended_demo as ex, import_detect as detect, scoped_delete, schema as s
from app.core.db import engine
from sqlalchemy import select


def test_mixed_classification_and_legacy_package():
    files=ex.sources()
    results={x['filename']:detect.detect(x['filename'],x['data']) for x in files}
    assert results['demo_077_water_history.xlsx']['kind']=='water'
    assert results['demo_077_journal.xlsx']['kind']=='journal'
    assert results['2025-05-10__report.xlsx']['passport']['report_number']=='DEMO-LAB-077-2025-05-10'
    for x in files:
        r=results[x['filename']]
        if x['kind']=='operation' and x['filename'].endswith('.xlsx'):
            assert r['kind']=='operation' and r['section']==x['section'] and r['rows']>=10
        if x['kind']=='lab_pdf':assert r['kind']=='original'
    assert len(ex.sources_with_common())==64


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_common_archive_rename_and_scoped_originals(monkeypatch):
    monkeypatch.setitem(ex.CONTEXT,'organization','ДЕМО · FracLab test '+uuid4().hex)
    c=TestClient(app)
    request={'files':('077-plus.zip',ex.archive(include_common=True))}
    check=c.post('/api/workflow/bundle/check',files=request)
    assert check.status_code==200 and check.json()['total']==64
    load=c.post('/api/workflow/bundle/load',files=request);assert load.status_code==200,load.text
    result=load.json();assert result['loaded']==64,result
    with engine().connect() as con:org=con.scalar(select(s.organization.c.id).where(s.organization.c.name==ex.CONTEXT['organization']))
    try:
        tree=c.get('/api/tree').json()['objects'];op=result['operation_id']
        common=[f for f in tree['stage_files'] if f['operation_id']==op and f['stage']==0]
        assert len(common)==2
        items=[{'kind':'stage_file','id':f['id']} for f in common]
        r=c.post('/api/documents/archive',json={'items':items});assert r.status_code==200,r.text
        with ZipFile(BytesIO(r.content)) as z:
            assert set(z.namelist())=={f['original_name'] for f in common}
            assert z.testzip() is None
        assert c.post('/api/documents/archive',json={'items':[{'kind':'stage_file','id':99999999}]}).status_code==409
        r=c.put(f'/api/objects/operation/{op}/display-name',json={'value':'Отображаемое название'})
        assert r.status_code==200,r.text
        item=next(o for o in c.get('/api/tree').json()['objects']['operation'] if o['id']==op)
        assert item['display_name']=='Отображаемое название' and item['operation_key']==ex.CONTEXT['operation']
        assert c.put(f'/api/objects/operation/{op}/display-name',json={'value':''}).status_code==200
    finally:
        if org:scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
