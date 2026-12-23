from io import BytesIO
from openpyxl import Workbook
from fastapi.testclient import TestClient
from app.main import app
from app.core import charts,maintenance
from app.imports.validate import analyze
from app.imports.purpose import compatible,suggest
from app.imports import review
import pytest

def row(t,v,rate=100,**kwargs):
    return {'row':int(t)+2,'values':{'elapsed_min':t,'viscosity_mpas':v,'shear_rate_s_inv':rate,**kwargs}}
def dataset(rows,target='grace_detail',purpose='stability',**kwargs):
    s={'job_id':8,'original_name':'1.0.xlsx','target':target,'sheet':'Data','label':'Рецептура 1.0','rows':rows,'purpose':purpose,'report_id':1,'report_number':'103','well':'9001','field':'Демо-месторождение',**kwargs}
    return {'series':[s],'water':[],'notes':[]}

def test_20_min_interpolation():
    # Synthetic readings at 19 and 21 minutes. Interpolation only.
    assert charts.at_time([row(19,31.1),row(21,31.4)],20)==(pytest.approx(31.25),'линейная интерполяция')
    assert charts.at_time([row(19,31.1)],20) is None
    assert charts.at_time([row(20,31.25)],20)==(31.25,'измерено')
    assert charts.at_time([row(20,30),row(20,31)],20) is None

def test_breakdown_threshold_and_hold():
    r=[row(0,200),row(10,100),row(20,40),row(30,40)]
    assert charts.breakdown(r,60,8)==pytest.approx(16.6666667)
    assert charts.breakdown(r,60,20) is None
    assert charts.breakdown([row(0,40),row(10,30)],60,5) is None
    assert charts.breakdown([row(0,100),row(1,30),row(2,100)],60,2) is None
    assert charts.breakdown([row(0,100),row(0,30)],60,1) is None

def test_breakdown_no_crossing_between_shear_regimes():
    d=dataset([row(0,200),row(10,40,511),row(20,40),row(30,40)])
    r=charts.build(d,'breakdown',threshold=60,hold=5,shear=100)
    assert not r['curves'] and r['records'][0]['break_min'] is None
    with pytest.raises(ValueError):charts.build(d,'breakdown',threshold=None,hold=5,shear=100)

def test_shear_three_axes_and_selection():
    d=dataset([row(1,30,sample_temp_c=58),row(2,400,511,sample_temp_c=58)],purpose='sst')
    r=charts.build(d,'sst');assert {x['axis'] for x in r['curves']}=={'left','right','shear'}
    assert not charts.build(d,'sst',selected=[])['curves']
    assert charts.build(d,'sst',selected=[r['catalog'][0]['id']])['curves']
    assert not charts.build(d,'stability')['curves']

def test_brookfield_explicit_confirmation():
    d=dataset([{'row':2,'values':{'interval':'00:10.0','viscosity_raw':100,'temperature_raw':90,'shear_rate_raw':100}}],target='brookfield')
    assert not charts.build(d,'stability')['curves']
    assert any('без подтверждённых единиц' in n for n in charts.build(d,'stability')['notes'])
    assert not any('Brookfield' in n for n in charts.build(dataset([row(0,200)]),'stability')['notes'])
    r=charts.build(d,'stability',confirmed_brookfield=True)
    assert r['curves'][0]['points'][0][0]==pytest.approx(1/6)
    assert charts.interval_minutes('00:60.0') is None
    assert charts.interval_minutes('10') is None
    assert charts.interval_minutes('00:00.0') is None
    assert charts.build(d,'custom',x='temperature_raw',y='viscosity_raw')['curves'][0]['points']==[[90,100,2]]

def test_season_source_and_mineralization_ambiguity():
    d=dataset([row(19,31.1),row(21,31.4)],target='hydration_curve',purpose='hydration')
    d['water']=[{'report_id':1,'date':'2025-07-15','source':'Озеро','field':'Демо-месторождение','value':120.5,'row':22}]
    r=charts.build(d,'season');assert r['records'][0]['season']=='Лето'
    r=charts.build(d,'mineral_hydration');assert r['curves'][0]['points'][0][:2]==[120.5,pytest.approx(31.25)]
    d['water']*=2
    assert not charts.build(d,'mineral_hydration')['curves']
    d['water']=d['water'][:1];d['series'][0]['rows'][0]['values']['context_unverified']=True
    assert not charts.build(d,'mineral_hydration')['curves']

def test_normalized_series_import():
    w=Workbook();s=w.active;s.title='Гидратация';s.append(['Серия','Время, мин','Вязкость, сП','Нижняя граница, сП','Верхняя граница, сП','Температура, °C']);s.append(['А',19,31.1,29.6,32.6,24]);s.append(['А',21,31.4,29.9,32.9,24]);t=w.create_sheet('Вязкость от температуры');t.append(['Серия','Температура, °C','Вязкость, сП']);t.append(['А',24,30]);b=BytesIO();w.save(b);r=analyze(b.getvalue());assert r.template=='lab_series';assert len(r.candidates)==3 and r.summary()['errors']==0
    assert compatible('lab_series',r.template) and compatible('hydration',r.template)
    assert suggest('hydration.xlsx')=='hydration'
    assert suggest('temperature.xlsx')=='temperature'

def test_bounds_in_normalized_series():
    w=Workbook();s=w.active;s.title='Hydration';s.append(['Серия','Время, мин','Вязкость, сП','Нижняя граница, сП']);s.append(['А',20,30,31]);b=BytesIO();w.save(b);assert analyze(b.getvalue()).summary()['warnings']>=1 and analyze(b.getvalue()).summary()['errors']==0

def test_chart_api_and_confirmation(monkeypatch):
    d=dataset([row(1,100,sample_temp_c=89),row(2,80,sample_temp_c=89)])
    monkeypatch.setattr(charts,'load',lambda *args:d)
    c=TestClient(app);r=c.post('/api/charts',json={'kind':'stability','report_id':1});assert r.status_code==200 and len(r.json()['curves'])==3
    assert c.get('/api/charts/catalog?report_id=1').json()['catalog']
    assert c.post('/api/charts',json={'kind':'breakdown'}).status_code==422
    assert c.post('/api/charts',json={'kind':'custom','x':'bad','y':'bad'}).status_code==422
    called=[];monkeypatch.setattr(maintenance,'delete_job',lambda job_id:called.append(job_id) or {'ok':True})
    assert c.post('/api/imports/8/delete',json={'confirmation':'yes'}).status_code==422 and called==[]
    assert c.post('/api/imports/8/delete',json={'confirmation':'УДАЛИТЬ'}).status_code==200 and called==[8]
    assert c.get('/static/charts.js').status_code==200

def test_report_chart_requires_exact_references():
    from zipfile import ZipFile
    from app.imports.report_curves import extract
    from app.imports.validate import Result,norm,value,rule
    from app.imports.reader import Cell
    xml='''<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><c:chart><c:title><a:t>График набора вязкости</a:t></c:title><c:plotArea><c:lineChart><c:ser><c:tx><c:strRef><c:f>'График набора вязкости'!$M$1</c:f></c:strRef></c:tx><c:cat><c:numRef><c:f>'График набора вязкости'!$N$2:$N$12</c:f></c:numRef></c:cat><c:val><c:numRef><c:f>'График набора вязкости'!$M$2:$M$12</c:f></c:numRef></c:val></c:ser></c:lineChart><c:catAx><c:title><a:t>Время, мин</a:t></c:title></c:catAx><c:valAx><c:title><a:t>Вязкость, сП</a:t></c:title></c:valAx></c:plotArea></c:chart></c:chartSpace>'''
    for wrong in (False,True):
        buf=BytesIO()
        with ZipFile(buf,'w') as z:z.writestr('xl/charts/chart1.xml',xml.replace('$N$2:$N$12','$L$2:$L$12') if wrong else xml)
        result=Result('xlsx',template='report_modern',sheets={'График набора вязкости':[(1,{13:Cell('Рецептура'),14:Cell('время, мин')})]+[(i,{13:Cell(i*2),14:Cell(i-2)}) for i in range(2,13)]})
        extract(buf.getvalue(),result,norm,value,rule)
        assert len(result.candidates)==(0 if wrong else 11)
        if not wrong:assert result.candidates[0]['values']['context_unverified'] is True
