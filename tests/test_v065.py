"""Import template downloads and the compact dialog contract."""
from io import BytesIO
from zipfile import ZipFile
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.main import app
from app.imports.templates import catalog


def test_template_archive_and_single_downloads():
    client=TestClient(app)
    rows=catalog()
    assert len(rows)==7
    response=client.get('/api/import-templates/archive')
    assert response.status_code==200
    assert response.headers['content-type']=='application/zip'
    assert 'GRP_templates.zip' in response.headers['content-disposition']
    with ZipFile(BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        assert archive.namelist()==[row['filename'] for row in rows]
        for row in rows:
            single=client.get('/api/import-templates/'+row['id'])
            assert single.status_code==200
            a=load_workbook(BytesIO(archive.read(row['filename'])))
            b=load_workbook(BytesIO(single.content))
            assert a.sheetnames==b.sheetnames
            for name in a.sheetnames:
                assert list(a[name].values)==list(b[name].values)
            a.close();b.close()
    assert client.get('/api/import-templates/unknown').status_code==404


def test_compact_dialog_order_and_controls():
    html=TestClient(app).get('/').text
    start=html.index('<dialog id="importmodal"')
    end=html.index('</dialog>',start)
    dialog=html[start:end]
    ids=('importintro','templatearchive','dropzone','iqueue','importtarget','istart')
    offsets=[dialog.index('id="'+i+'"') for i in ids]
    assert offsets==sorted(offsets)
    assert 'id="ifiles" multiple' in dialog
    for obsolete in ('pickfolder','ifolder','ihistory','ifinish','targetpath','targetbadge'):
        assert 'id="'+obsolete+'"' not in dialog
    assert '<dialog id="templatemodal"' in html
    assert 'id="dbtitle" tabindex="-1" autofocus' in html
