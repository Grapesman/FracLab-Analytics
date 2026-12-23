"""Import diagnostics retain actual sheet, cell, original value and expected type."""
from io import BytesIO
from openpyxl import Workbook
from app.imports.validate import analyze
from app.imports.templates import HYDRATION, PASSPORT, WATER
from fastapi.testclient import TestClient
from app.main import app


def payload(w):
    out=BytesIO();w.save(out);return out.getvalue()


def test_invalid_curve_cell():
    w=Workbook();s=w.active;s.title='Гидратация';s.append([h for h,*_ in HYDRATION]);s.append(['test',1,'not numeric',None,None,24,511]);r=analyze(payload(w))
    issue=next(i for i in r.issues if i['code']=='invalid_value')
    assert issue['sheet']=='Гидратация' and issue['cell']=='C2' and issue['original']['value']=='not numeric' and issue['expected']=='number'
    assert r.summary()['errors']>0


def test_report_water_error_location_and_missing_header():
    w=Workbook();p=w.active;p.title='Паспорт';p.append(['GRP_REPORT_V1']);p.append([h for h,*_ in PASSPORT if h!='Месторождение']);p.append(['Demo','701','7','1','2024-01-01','2024-01-01','Lake',89]);s=w.create_sheet('Состав воды');s.append([h for h,*_ in WATER]);s.append(['Общая минерализация','мг/л','bad',None]);r=analyze(payload(w))
    assert any(i['code']=='missing_header' and 'Месторождение' in i['message'] for i in r.issues)
    assert any(i['code']=='invalid_value' and i['sheet']=='Состав воды' and i['cell']=='C2' and i['original']['value']=='bad' for i in r.issues)


def test_dialog_is_separate():
    html=TestClient(app).get('/').text
    assert 'id="importissuesmodal"' in html and 'id="importissuesclose"' in html
    assert f'v{app.version}' in html


def test_partial_curve_header_explains_missing_columns():
    w=Workbook();s=w.active;s.title='Гидратация';s.append(['Серия','Время, мин','Ошибочный заголовок']);s.append(['test',1,22]);r=analyze(payload(w))
    assert r.template=='unknown'
    issue=next(i for i in r.issues if i['code']=='missing_header')
    assert 'Вязкость, сП' in issue['message'] and issue['row']==1 and issue['cell'] is None
