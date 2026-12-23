"""Standard import templates and guarded maintenance. Never resets the user's DB in tests."""
from io import BytesIO
from datetime import date
from pathlib import Path
from contextlib import contextmanager
import runpy
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from app.main import app
from app.imports import templates, purpose, validate
from app.core import db_management as dm, schema as s, charts


def filled(key):
    filename,raw=templates.workbook(key);w=load_workbook(BytesIO(raw))
    for sheet,cols,marker in templates.SPECS[key][4]:
        ws=w[sheet];start=3 if marker else 2
        values={'Паспорт':['Демо-ДО','Демо-месторождение','005А','01','103',date(2026,6,6),date(2026,6,5),'Озеро',90],
                'Состав воды':['Общая минерализация','мг/л',120.5,'='],
                'Рецептуры':['R1','Гелеобразователь','Тестовый реагент','кг/м³',3.6,None,'001'],
                'Гидратация':['R1',19,30,28,32,24,511],
                'Вязкость от температуры':['R1',24,30,28,32,511],
                'Измерения':['R1',0,100,89,100,20,1,100],
                'Журнал':['001',date(2026,6,6),'Демо-ДО','Демо-месторождение','005А','01','Лаборатория','Тест',89,100,20,30]}[sheet]
        for col,val in enumerate(values,1):ws.cell(start,col,val)
        if sheet=='Измерения':
            for col,val in enumerate(['R1',10,40,89,100,10,1,100],1):ws.cell(start+1,col,val)
        if sheet=='Гидратация':
            for col,val in enumerate(['R1',21,31,29,33,24,511],1):ws.cell(start+1,col,val)
    buf=BytesIO();w.save(buf);return filename,w,buf.getvalue()


@pytest.mark.parametrize('key',list(templates.SPECS))
def test_template_blank_and_filled(key):
    filename,raw=templates.workbook(key);w=load_workbook(BytesIO(raw));spec=templates.SPECS[key]
    for sheet,cols,marker in spec[4]:
        row=2 if marker else 1
        assert [w[sheet].cell(row,i).value for i in range(1,len(cols)+1)]==[c[0] for c in cols]
        assert all(w[sheet].cell(row+1,i).value is None for i in range(1,len(cols)+1))
    assert validate.analyze(raw).summary()['errors']>0 # unfilled template must not pass
    filename,w,raw=filled(key);r=validate.analyze(raw);assert r.candidates and r.summary()['errors']==0,r.issues
    assert purpose.suggest(filename,r.template)==spec[2]
    assert purpose.compatible(spec[2],r.template)
    assert r.summary()['warnings']==0,r.issues


def test_standard_report_reorder_and_invalid_unit():
    _,w,_=filled('report');ws=w['Состав воды'];ws.insert_rows(1,3)
    # Swap the names and values of the first and third columns (not fixed addresses).
    for row in (4,5):ws.cell(row,1).value,ws.cell(row,3).value=ws.cell(row,3).value,ws.cell(row,1).value
    out=BytesIO();w.save(out);r=validate.analyze(out.getvalue());assert not r.issues
    water=next(x for x in r.candidates if x['target']=='water');assert water['values']['value']==120.5 and water['values']['name']=='Общая минерализация'
    passport=next(x for x in r.candidates if x['target']=='report_passport');assert passport['values']['well']=='005А' and passport['values']['pad']=='01'
    ws.cell(5,2,'кг/м³');out=BytesIO();w.save(out);assert any(i['code']=='unit_review' for i in validate.analyze(out.getvalue()).issues)


def test_normalized_series_chart_and_time():
    _,w,data=filled('sst');r=validate.analyze(data);assert r.template=='normalized_measurements';assert len(r.candidates)==2
    ser=dict(job_id=1,target='normalized_measurement',sheet='Измерения',label='R1',purpose='sst',report_id=1,report_number='103',well='005А',field='Демо-месторождение',original_name='sst.xlsx',rows=r.candidates)
    d={'series':[ser],'water':[],'notes':[]};built=charts.build(d,'sst');assert {x['axis'] for x in built['curves']}=={'left','right','shear'}
    ser['purpose']='recipe_1_0';assert charts.build(d,'stability')['curves']
    assert charts.build(d,'breakdown',threshold=50,hold=1,shear=100)['records']
    w['Измерения']['B3']=0;out=BytesIO();w.save(out);assert any(x['code']=='time_order' for x in validate.analyze(out.getvalue()).issues)


def test_maintenance_allowlist_and_grants():
    assert set(dm.RESET_TABLES).isdisjoint(dm.PRESERVED_TABLES)
    assert set(dm.RESET_TABLES)|set(dm.PRESERVED_TABLES)==set(s.metadata.tables.values())
    assert len(dm.RESET_TABLES)==25 and len(dm.PRESERVED_TABLES)==3
    assert all(fk.column.table in dm.RESET_TABLES for t in dm.RESET_TABLES for fk in t.foreign_keys if fk.column.table not in dm.PRESERVED_TABLES)
    m=runpy.run_path(str(Path(__file__).parents[1]/'alembic/versions/0007_ui_reset.py'))
    assert set(m['TABLES'].split(', '))|{'core.stage_file','core.frac_stage','core.water_registry_file','staging.operation_dataset'}=={t.fullname for t in dm.RESET_TABLES}
    assert m['down_revision']=='0006'


def test_reset_order_guards_and_failure(monkeypatch):
    from sqlalchemy import URL
    expected={t.fullname:1 for t in dm.RESET_TABLES};zero=dict.fromkeys(expected,0);calls=[]
    monkeypatch.setattr(dm,'database_url',lambda:URL.create('postgresql',username='grp_app',host='db',database='grp'))
    class Conn:
        def execute(self,statement,*args,**kwargs):calls.append(str(statement))
    class Engine:
        @contextmanager
        def begin(self):
            calls.append('BEGIN');yield Conn();calls.append('COMMIT')
    monkeypatch.setattr(dm,'engine',lambda:Engine());counts=iter([expected,zero]);monkeypatch.setattr(dm,'counts_on',lambda c:next(counts))
    def forbidden_backup():
        pytest.fail('UI reset must not generate a backup')
    monkeypatch.setattr(dm,'make_backup',forbidden_backup)
    monkeypatch.setattr(dm,'result_with_cleanup',lambda result,**kw:result)
    result=dm.reset(expected)
    assert result=={'ok':True,'before':expected,'after':zero}
    lock=next(i for i,v in enumerate(calls) if v.startswith('LOCK TABLE'))
    truncate=next(i for i,v in enumerate(calls) if v.startswith('TRUNCATE TABLE'))
    assert 'ACCESS EXCLUSIVE' in calls[lock]
    assert lock<truncate<calls.index('COMMIT')
    assert not any('CASCADE' in x for x in calls if x.startswith('TRUNCATE'))
    calls.clear();monkeypatch.setattr(dm,'counts_on',lambda c:expected)
    with pytest.raises(ValueError,match='Данные изменились'):dm.reset(zero)
    assert not any(x.startswith('TRUNCATE') for x in calls)
    calls.clear()
    with pytest.raises(ValueError,match='Контроль количества'):dm.reset(expected)
    assert any(x.startswith('TRUNCATE') for x in calls) and 'COMMIT' not in calls
    calls.clear()
    monkeypatch.setattr(dm,'database_url',lambda:URL.create('postgresql',username='grp_app',host='remote',database='grp'))
    with pytest.raises(ValueError,match='локальной'):dm.reset(expected)
    assert calls==[]


def test_api_confirmation_templates(monkeypatch):
    c=TestClient(app);called=[];monkeypatch.setattr(dm,'reset',lambda counts:called.append(counts) or {'ok':True})
    assert c.post('/api/maintenance/reset',json={'confirmation':'да','counts':{}}).status_code==422 and called==[]
    assert c.post('/api/maintenance/reset',json={'confirmation':'ОЧИСТИТЬ GRP','counts':{}}).status_code==200 and called==[{}]
    assert len(c.get('/api/import-templates').json())==7
    r=c.get('/api/import-templates/report');assert r.status_code==200 and 'report.xlsx' in r.headers['content-disposition'];assert r.content[:2]==b'PK'
    assert c.get('/api/import-templates/bad').status_code==404
    assert c.get('/static/maintenance.js').status_code==200
    assert 'resetmodal' in c.get('/').text


@pytest.mark.skipif(__import__('os').getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_inventory_and_reset_privileges_readonly():
    # Never run TRUNCATE against the actual user database in an automatic test.
    from app.core.db import engine
    from sqlalchemy import text
    o=dm.overview();assert set(o['counts'])=={t.fullname for t in dm.RESET_TABLES}
    for k in dm.KINDS:
        result=dm.inventory(k,0,1);assert result['total']>=len(result['rows'])
    with engine().connect() as c:
        for t in dm.RESET_TABLES:
            assert c.execute(text("SELECT has_table_privilege('grp_app', :table, 'TRUNCATE')"),{'table':t.fullname}).scalar_one()
            assert not c.execute(text("SELECT has_table_privilege('grp_viewer', :table, 'TRUNCATE')"),{'table':t.fullname}).scalar_one()
        for t in dm.PRESERVED_TABLES:
            assert not c.execute(text("SELECT has_table_privilege('grp_app', :table, 'TRUNCATE')"),{'table':t.fullname}).scalar_one()
