from io import BytesIO
from openpyxl import load_workbook
from app.core.import_detect import detect
from app.core import import_library as library
from app.imports.templates import instrument_workbook


def test_instrument_roundtrip():
    for device,values in [('brookfield',[120,600,5,170,510,60,'00:01.0','B5',469,None,None,None,'00:00:01']),
                          ('grace',[1,1,0,0.43,25.4,389,600,511,42,82,35,81,0,0])]:
        for purpose in ['sst','stability','rcp','experiments']:
            name,payload=instrument_workbook(device,purpose)
            w=load_workbook(BytesIO(payload))
            for i,v in enumerate(values,1):
                w.active.cell(2,i,v)
            out=BytesIO()
            w.save(out)
            result=detect(name,out.getvalue())
            assert result['kind']=='lab' and result['rows']==1,result
            assert result['purpose']==('auto' if purpose=='experiments' else purpose),result


def test_single_templates():
    for row in library.catalog_rows():
        response=library.single_template(row['id'])
        assert load_workbook(BytesIO(response.body),read_only=True).sheetnames


def test_download_routes():
    from app.main import app
    assert '/api/template-library/instrument/{device}/{purpose}' in {r.path for r in app.routes}
    for group in ('report','recipes','operation','op:preparation','op:diagnostics','op:reporting','all'):
        assert library.group_rows(group)
