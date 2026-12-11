from datetime import date
from io import BytesIO
from zipfile import ZipFile
from app.imports.reader import xlsb_epoch,serial_date
from app.imports.purpose import suggest,compatible
from app.imports.validate import analyze
from test_imports import workbook
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.imports import review

def test_purpose_is_hint():
    assert suggest('22-07-Сдвиг.xls')=='sst'
    assert suggest('1.0.xlsx')=='recipe_1_0'
    assert suggest('1.5+0.5RCP.xlsx')=='rcp'
    assert suggest('1.0+0.5.xlsx')=='combined'
    assert not compatible('report','grace_m5600')
    assert compatible('combined','brookfield_pvs')
    assert not compatible('sst','journal')

def bin_book(flag):
    b=BytesIO()
    with ZipFile(b,'w') as z:z.writestr('xl/workbook.bin',b'\x99\x01\x04'+flag.to_bytes(4,'little'))
    return b.getvalue()

@pytest.mark.parametrize('flag,epoch',[(0,1900),(1,1904),(0x10000,1900)])
def test_epoch(flag,epoch):
    assert xlsb_epoch(bin_book(flag))==epoch

def test_serial_date():
    assert serial_date(43165,1900)=='2018-03-06'
    assert serial_date(43844,1900)=='2020-01-14'
    assert serial_date(1,1904)=='1904-01-02'
    for value,epoch in [(60,1900),(1,None),(0.5,1900),(True,1900)]:
        with pytest.raises(ValueError):serial_date(value,epoch)

def test_numbering_reset():
    headers=['№ теста','Дата','ДО','Месторождение','Скважина','Куст','Начальная вязкость (сП)','Конечная вязкость (сП)']+[f'field{i}' for i in range(20)]
    r=analyze(workbook(headers,[list(range(1,21))+list(range(12,20)),['001','06.06.2026','Демо-ДО','Демо-месторождение','005А','01',300,0]]))
    assert len(r.candidates)==1 and r.summary()['errors']==0

def test_assignment_api(monkeypatch):
    monkeypatch.setattr(review,'assign',lambda job,**data:{'job':job,**data})
    c=TestClient(app);r=c.put('/api/imports/8/assignment',json={'report_id':1,'purpose':'sst','confirmed':True})
    assert r.status_code==200 and r.json()['report_id']==1
    assert c.put('/api/imports/8/assignment',json={'report_id':0}).status_code==422

def test_connection_no_password(monkeypatch):
    monkeypatch.setenv('HOST_DB_PORT','5440')
    j=TestClient(app).get('/api/connection').json()
    assert j['jdbc']=='jdbc:postgresql://127.0.0.1:5440/grp' and 'password' not in j

def test_journal_explicit_celsius_and_date_punctuation():
    headers=['№ теста','Дата','ДО','Месторождение','Скважина','Температура (°C)']
    r=analyze(workbook(headers,[['1','06.12.2020.','Демо-ДО','Демо-месторождение','005А','87℃'],['2','07.12.2020','Демо-ДО','Демо-месторождение','005А','89-84']]))
    assert r.candidates[0]['values']['formation_temp_c']==87
    assert r.candidates[0]['values']['test_date']=='2020-12-06'
    assert r.candidates[0]['transformations']['formation_temp_c']['from']['value']=='87℃'
    assert r.candidates[1]['status']=='error'
