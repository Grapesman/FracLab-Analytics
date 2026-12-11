from io import BytesIO
from pathlib import Path
from datetime import datetime
import pytest
from openpyxl import Workbook
from app.imports.reader import Cell,detect_format
from app.imports.validate import analyze,value,rule,numeric
from app.imports.store import save_original
from fastapi.testclient import TestClient
from app.main import app
from app.imports import store

HEADERS=['Ramp NO','Cycle No','Ramp Step No','Elapsed Time(min)','Sample Temp (°C)','Pressure (psi)','Rotor(RPM)','Shear Rate(1/s)','Shear Stress (Pa)','Viscosity (mPa.s)','Bath Temp(°C)','Fann dial reading(deg.)','PV','YP']
ROW=[1,1,0,0.5,90,400,117,100,50,500,91,20,0,0]

def workbook(headers, rows, at=1, shift=0):
    w=Workbook();s=w.active;s.title='Опыт'
    for i, h in enumerate(headers,shift+1):
        if h is not None:s.cell(at,i,h)
    for n,r in enumerate(rows,at+1):
        for i,v in enumerate(r,shift+1):
            if v is not None:s.cell(n,i,v)
    b=BytesIO();w.save(b);return b.getvalue()

def test_shift_and_reorder():
    original=analyze(workbook(HEADERS,[ROW])); shifted=analyze(workbook(HEADERS[::-1],[ROW[::-1]],at=22,shift=4))
    assert original.template==shifted.template=='grace_m5600'
    assert original.candidates[0]['values']==shifted.candidates[0]['values']
    assert shifted.candidates[0]['sources']['viscosity_mpas']=='I23'
    assert shifted.summary()['errors']==0

@pytest.mark.parametrize('bad',[None,'abc',True,-1,'NaN','inf',datetime(2026,1,1),'=1+2'])
def test_required_bad_values(bad):
    row=ROW.copy();row[9]=bad
    r=analyze(workbook(HEADERS,[row],at=8))
    assert any(x['cell']=='J9' and x['severity']=='error' for x in r.issues)
    assert r.candidates[0]['status']=='error'


def test_zero_and_optional_missing():
    row=ROW.copy();row[9]=0;row[5]=None
    r=analyze(workbook(HEADERS,[row])); c=r.candidates[0]['values']
    assert c['viscosity_mpas']==0 and c['pressure_psi'] is None
    assert r.summary()['errors']==0


def test_decimal_comma_logged():
    row=ROW.copy();row[9]=' 1,25 '
    c=analyze(workbook(HEADERS,[row])).candidates[0]
    assert c['values']['viscosity_mpas']==1.25
    assert c['transformations']['viscosity_mpas']['from']['value']==' 1,25 '


def test_wrong_unit_and_duplicate_header():
    headers=HEADERS.copy();headers[9]='Viscosity (Pa.s)'
    r=analyze(workbook(headers,[ROW])); assert any(x['code']=='missing_header' for x in r.issues)
    r=analyze(workbook(HEADERS+[HEADERS[9]],[ROW+[999]]));assert any(x['code']=='duplicate_header' for x in r.issues)


def test_negative_time_absolute_temperature_and_fractional_ramp():
    row=ROW.copy();row[0]=1.3;row[3]=-1;row[4]=-300
    r=analyze(workbook(HEADERS,[row])); assert {'A2','D2','E2'}<={i['cell'] for i in r.issues if i['severity']=='error'}


def test_journal_whole_and_identifiers():
    headers=['№ теста','Дата','ДО','Месторождение','Скважина','Куст','Начальная вязкость (сП)']
    rows=[['001','06.06.2026','Демо-ДО','Демо-месторождение','005А','01',300],['002','07.06.2026','Демо-ДО','Другое','0002',None,0]]
    r=analyze(workbook(headers,rows,at=6,shift=2)); assert r.template=='journal' and len(r.candidates)==2
    assert r.candidates[0]['values']['well']=='005А' and r.candidates[0]['values']['pad']=='01'
    assert r.candidates[1]['values']['well']=='0002'
    headers[0]=42;r=analyze(workbook(headers,rows));assert any(x['code']=='missing_header' for x in r.issues)


def test_unknown_template_and_corrupt():
    r=analyze(workbook(['other'],[[123]]));assert r.template=='unknown' and r.summary()['errors']>0 and r.sheets
    with pytest.raises(ValueError):detect_format(b'not excel')


def test_original_unchanged(tmp_path,monkeypatch):
    import hashlib
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path)); b=workbook(HEADERS,[ROW]); sha=hashlib.sha256(b).hexdigest()
    name=save_original(b,sha,'xlsx'); assert (tmp_path/name).read_bytes()==b
    assert save_original(b,sha,'xlsx')==name and len(list(tmp_path.iterdir()))==1


def test_import_api(monkeypatch):
    captured=[]
    def fake(data,name):captured.append((data,name));return {'job_id':7,'status':'validated','duplicate':False}
    monkeypatch.setattr(store,'store',fake)
    b=workbook(HEADERS,[ROW]);client=TestClient(app)
    r=client.post('/api/imports',files={'file':('sample.xlsx',b,'application/octet-stream')})
    assert r.status_code==201 and r.json()['job_id']==7 and captured==[(b,'sample.xlsx')]


def test_brookfield_structure():
    headers=['Viscosity','Speed','Shear Stress','Shear Rate','Temperature','Pressure']
    r=analyze(workbook(headers,[[500,100,50,100,90,400]],at=7,shift=3));assert r.template=='brookfield_pvs' and r.summary()['errors']==0

def test_journal_numbering_row_not_a_test():
    headers=['№ теста','Дата','ДО','Месторождение','Скважина','Куст','Начальная вязкость (сП)','Конечная вязкость (сП)']
    r=analyze(workbook(headers,[[1,2,3,4,5,6,8,9],['001','06.06.2026','Демо-ДО','Демо-месторождение','005А','01',300,0]]))
    assert len(r.candidates)==1 and r.summary()['errors']==0
