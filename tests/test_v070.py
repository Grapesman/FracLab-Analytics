import os
from uuid import uuid4
import pytest
from app.core import charts,workflow,scoped_delete
from app.main import app
from fastapi.testclient import TestClient

def series(i,points):
    return dict(job_id=i,well='01',sheet='T',label='A',original_name='T.xlsx',
        target='temperature_curve',report_number='1',report_id=1,purpose='temperature',
        rows=[dict(row=j,values=dict(sample_temp_c=x,viscosity_mpas=y,lower_mpas=y-1,upper_mpas=y+1))
              for j,(x,y) in enumerate(points,2)])

@pytest.mark.parametrize('mode,width', [('percent',5),('columns',None),('absolute',1)])
def test_fixed_reference(mode,width):
    ref=series(1,[(10,20),(20,20)])
    now=series(2,[(9,3),(10,19),(11,18),(15,21),(20,25),(21,33)])
    old=series(3,[(10,20),(11,20)])
    d=dict(notes=[],series=[ref,now,old])
    j=charts.build(d,'temperature',reference_id=charts.series_id(ref),tolerance_mode=mode,
        tolerance=width,history_ids=[charts.series_id(old)])
    assert len(j['curves'])==5 and j['curves'][1]['history']
    assert [r['status'] for r in j['records']]==['Ниже','Выше']
    assert j['curves'][-1]['points'][0][1]==21
    assert 'из 4' in j['notes'][0] and 'эталона 2' in j['notes'][0]
    with pytest.raises(ValueError):charts.build(d,'temperature',reference_id='unknown')
    with pytest.raises(ValueError):charts.build(d,'temperature',selected=[charts.series_id(ref)],reference_id=charts.series_id(ref))
    assert len(charts.build(d,'temperature')['curves'])==3

def test_invalid_reference():
    from app.core.corridor import limits
    r=series(1,[(1,20),(1,22)])['rows']
    with pytest.raises(ValueError):limits(r,'sample_temp_c','columns',None)
    r[0]['values']['upper_mpas']=19
    with pytest.raises(ValueError):limits(r[:1],'sample_temp_c','columns',None)

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_operation_files(tmp_path,monkeypatch):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    from app.core.service import create_object
    org=create_object('organization',str(uuid4()))
    try:
        well=create_object('well','01',create_object('field','field',org))
        op=create_object('operation','A',well)
        c=TestClient(app)
        b='Время\tДавление\nмин\tатм\n0\t1,5\n1\t2'.encode()
        def put(w=well,stage=3):
            return c.post(f'/api/wells/{w}/operations/{op}/files',data=dict(section='main',stage=stage),files={'file':('Тест.txt',b)})
        assert put(w=well+1).status_code==404
        key=put().json()['id']
        assert put().json()['duplicate'] and put(stage=4).json()['id']!=key
        path='/api/stage-files/'+str(key)
        assert c.get(path).content==b
        assert c.get(path+'/channels').json()['curves'][0]['points'][0]==[0,1.5,3]
        assert c.get(path+'/channels?channel=2').status_code==422
        assert c.get('/api/tree').status_code==200
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
    assert not list(tmp_path.iterdir())
