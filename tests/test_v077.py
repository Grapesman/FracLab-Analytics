from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile
import os
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from app.core import service,water_registry as wr,scoped_delete,workflow,stage_templates as st,report_pdf
from app.main import app

def payload(tag):
    w=Workbook();ws=w.active;ws.append(wr.HEADERS)
    ws.append([tag,'ДО','2026-01-10','Месторождение','Источник',1,25,7,200,40,30,32,.5,200,'Лаборант',''])
    b=BytesIO();w.save(b);return b.getvalue()

def release(kind,key):
    scoped_delete.remove(kind,key,scoped_delete.preview(kind,key)['token'])

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_water_isolation_legacy_binding_shared_original_and_deletion(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    c=TestClient(app);org=service.create_object('organization',str(uuid4()))
    field=service.create_object('field','field',org)
    w1=service.create_object('well','01',field);w2=service.create_object('well','02',field)
    raw=payload(str(uuid4()))
    def upload(w=None):
        return c.post('/api/water-history'+('?well_id='+str(w) if w else ''),files={'file':('registry.xlsx',raw)})
    try:
        # Legacy file stays outside both wells until deliberately bound.
        old=upload().json()['id']
        assert c.get('/api/water-history',params={'well_id':w1}).json()['files']==[]
        assert c.put(f'/api/water-history/{old}/well',params={'well_id':w1}).status_code==200
        assert upload(w1).json()['id']==old
        assert c.put(f'/api/water-history/{old}/well',params={'well_id':w2}).status_code==409
        assert c.get('/api/water-history',params={'well_id':w2}).json()['files']==[]
        other=upload(w2).json()['id'];assert other!=old
        assert [x['id'] for x in c.get('/api/water-history',params={'well_id':w1}).json()['files']]==[old]
        assert [x['id'] for x in c.get('/api/water-history',params={'well_id':w2}).json()['files']]==[other]
        assert len(list(tmp_path.iterdir()))==1
        for key in (old,other):assert c.get(f'/api/water-history/{key}/original').content==raw
        # Removing the first well cannot remove the second's shared binary original.
        release('well',w1)
        assert c.get(f'/api/water-history/{old}/original').status_code==404
        assert c.get(f'/api/water-history/{other}/original').content==raw
    finally:
        release('organization',org)
    assert not list(tmp_path.iterdir())

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_input_documents_archive_scope(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    c=TestClient(app);org=service.create_object('organization',str(uuid4()))
    field=service.create_object('field','field',org)
    w1=service.create_object('well','01',field);w2=service.create_object('well','02',field)
    op1=service.create_object('operation','A',w1);op2=service.create_object('operation','B',w2)
    try:
        raw=payload(str(uuid4()))
        assert c.post(f'/api/water-history?well_id={w1}',files={'file':('water.xlsx',raw)}).status_code==200
        assert c.post(f'/api/water-history?well_id={w2}',files={'file':('other.xlsx',payload('other'))}).status_code==200
        pdf=st.demo_pdf('Input passport')
        workflow.attach_bytes(w1,op1,'passport.pdf',pdf,'water',0,'')
        workflow.attach_bytes(w1,op1,'design.pdf',pdf,'design',0,'')
        workflow.attach_bytes(w2,op2,'other.pdf',pdf,'water',0,'')
        rpt=service.create_object('report','lab',w1)
        report_pdf.attach(rpt,pdf,'lab.pdf')
        r=c.get(f'/api/wells/{w1}/input-documents/archive');assert r.status_code==200,r.text[:200]
        with ZipFile(BytesIO(r.content)) as z:
            assert set(z.namelist())=={'passport.pdf','water.xlsx','lab.pdf'}
            assert z.read('water.xlsx')==raw and z.read('lab.pdf')==pdf
        assert c.get('/api/wells/999999999/input-documents/archive').status_code==404
    finally:
        release('organization',org)
