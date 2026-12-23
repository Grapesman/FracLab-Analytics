from io import BytesIO
from zipfile import ZipFile
from collections import Counter
import os
import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.core import stage_templates as st, bundle_import as bundle, import_library as library
from app.main import app

def test_full_catalog_has_unique_filenames_and_covers_all_operation_sections():
    all_rows=library.group_rows('all')
    assert len(all_rows)==21
    assert len({r['filename'] for r in all_rows})==21
    assert {r['operation_section'] for r in all_rows if r['kind']=='operation'}==set(st.SECTIONS)
    assert [r['filename'] for r in library.group_rows('journal')]==['journal.xlsx']
    assert [r['filename'] for r in library.group_rows('water')]==['water_history_template.xlsx']
    assert len(library.group_rows('report'))==6
    assert library.group_rows('recipes')==library.group_rows('report')
    assert {r['operation_section'] for r in library.group_rows('op:diagnostics')}=={'injection','mini','redesign'}
    assert {r['operation_section'] for r in library.group_rows('op:reporting')}=={'field','acceptance','post_control','final'}
    assert 'Пески и проппанты' in {x['name'] for x in library.group_rows('op:water')[0]['sheets']}
    assert 'Пакерный лист' in {x['name'] for x in library.group_rows('op:design')[0]['sheets']}
    assert all(r['instructions'] and r['sheets'] and all(sh['columns'] for sh in r['sheets']) for r in all_rows)

def test_catalog_archives_single_downloads_and_blank_passport():
    c=TestClient(app)
    for group in ('all','water','journal','report','op:preparation','op:diagnostics','op:design'):
        response=c.get('/api/template-library',params={'group':group})
        assert response.status_code==200
        rows=response.json()
        archive=c.get('/api/template-library/archive',params={'group':group})
        assert archive.status_code==200
        with ZipFile(BytesIO(archive.content)) as z:
            assert z.testzip() is None
            assert z.namelist()==[r['filename'] for r in rows]
            for r in rows:
                a=load_workbook(BytesIO(z.read(r['filename'])),read_only=True)
                b=load_workbook(BytesIO(c.get('/api/template-library/file/'+r['id']).content),read_only=True)
                try:
                    assert a.sheetnames==b.sheetnames
                    for name in a.sheetnames:assert list(a[name].values)==list(b[name].values)
                    if r['kind']=='operation':
                        assert a[st.META]['A1'].value==st.VERSION and a[st.META]['B2'].value is None
                finally:a.close();b.close()
    assert c.get('/api/template-library',params={'group':'op:unknown'}).status_code==422
    assert c.get('/api/template-library/file/unknown').status_code==404
    assert c.get('/api/template-library/file/op-water',params={'well':1}).status_code==422

def uploaded(name,data):return UploadFile(filename=name,file=BytesIO(data))

def test_complete_old_and_new_bundle_zip_and_extracted_files():
    for edition in st.DEMO_EDITIONS:
        raw=st.demo_zip(edition)
        got,sources=bundle.validate_package([uploaded('edition.zip',raw)])
        assert got==edition and len(sources)==46
        assert Counter(s['filename'].rsplit('.',1)[-1] for s in sources)=={'xlsx':21,'pdf':22,'txt':3}
        with ZipFile(BytesIO(raw)) as z:
            for src in sources:assert src['data']==z.read(src['path'])
    srcs=st.demo_sources()
    got,rows=bundle.validate_package([uploaded(x['filename'],x['data']) for x in srcs])
    assert got==st.DEMO_EDITION and len(rows)==46
    assert rows[-1]['data']==srcs[-1]['data']

def test_bundle_rejects_missing_duplicate_and_modified_data():
    srcs=st.demo_sources()
    with pytest.raises(ValueError,match='Отсутствуют'):
        bundle.validate_package([uploaded(x['filename'],x['data']) for x in srcs[:-1]])
    with pytest.raises(ValueError,match='Повторяющееся'):
        bundle.validate_package([uploaded('same.pdf',b'a'),uploaded('same.pdf',b'b')])
    sample=next(x for x in srcs if x['filename']=='demo_incoming_materials.xlsx')
    w=load_workbook(BytesIO(sample['data']))
    w['Пески и проппанты']['K2']=123
    raw=BytesIO();w.save(raw);sample['data']=raw.getvalue()
    with pytest.raises(ValueError,match='отличается'):
        bundle.validate_package([uploaded(x['filename'],x['data']) for x in srcs])

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_bundle_preflight_does_not_create_objects():
    c=TestClient(app)
    before=c.get('/api/tree').json()['objects']
    result=c.post('/api/workflow/bundle/check',files={'files':('test.zip',st.demo_zip())})
    assert result.status_code==200,result.text
    data=result.json();assert data['total']==46 and data['well']==st.DEMO['well']
    assert len(data['items'])==46
    assert before==c.get('/api/tree').json()['objects']
