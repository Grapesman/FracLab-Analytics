from io import BytesIO
from pathlib import Path
import os
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from app.core import water_registry as wr,scoped_delete
from app.core.db import engine
from app.main import app

DEMO=Path(__file__).parents[1]/'app/reference/water_history_demo.xlsx'
TEMPLATE=DEMO.with_name('water_history_template.xlsx')

def test_source_layout_and_range_comparisons():
    a=wr.inspect(DEMO.read_bytes())
    assert a['recognized'] and a['count']==6 and a['errors']==0
    assert [(s['name'],s['header_row'],s['count']) for s in a['sheets']]==[('2024',3,3),('2025',3,3)]
    assert a['warnings']==1 and a['outside']==6 and a['uncertain']==1
    assert a['rows'][0]['Железо, мг/л']=='<0,5'
    assert a['rows'][2]['Железо, мг/л']==''
    assert a['rows'][0]['Дата отбора']=='2024-01-04'
    assert wr.compare_interval(wr.interval('<500'),wr.interval('Менее 500 мг/л',True,'Хлориды, мг/л'))=='within'
    assert wr.compare_interval(wr.interval('500'),wr.interval('<500',True,'Хлориды, мг/л'))=='outside'
    assert wr.compare_interval(wr.interval('<600'),wr.interval('<500',True,'Хлориды, мг/л'))=='uncertain'
    assert wr.inspect(TEMPLATE.read_bytes())['recognized']
    assert wr.inspect(TEMPLATE.read_bytes())['errors']==1

def test_missing_record_and_duplicate_header_are_blocked():
    w=load_workbook(DEMO);w['2024']['E4']=None;w['2025']['Q3']='№ пробы'
    b=BytesIO();w.save(b)
    r=wr.inspect(b.getvalue())
    assert r['recognized'] and r['errors']==2
    with pytest.raises(ValueError):wr.parse(b.getvalue())

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_preview_is_readonly_and_legacy_duplicate_supplements_analysis(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path));c=TestClient(app)
    buf=DEMO.read_bytes()
    def files():return {'file':('water_history_test_074.xlsx',buf)}
    before=c.get('/api/water-history').json()['files']
    p=c.post('/api/water-history/check',files=files());assert p.status_code==200 and p.json()['count']==6
    assert c.get('/api/water-history').json()['files']==before
    assert c.get('/api/water-history/template').content==TEMPLATE.read_bytes()
    assert c.get('/api/water-history/example').content==buf
    p=c.post('/api/water-history',files=files());assert p.status_code==200,p.text
    key=p.json()['id']
    try:
        table=wr.f
        with engine().begin() as conn:conn.execute(table.update().where(table.c.id==key).values(analysis={}))
        repeat=c.post('/api/water-history',files=files());assert repeat.status_code==200 and repeat.json()['duplicate']
        with engine().connect() as conn:
            record=conn.execute(select(table).where(table.c.id==key)).mappings().one()
            assert len(record['rows'])==6 and record['analysis']['outside']==6
        assert c.get(f'/api/water-history/{key}/original').content==buf
    finally:
        scoped_delete.remove('water_registry_file',key,scoped_delete.preview('water_registry_file',key)['token'])
    assert not list(tmp_path.iterdir())
