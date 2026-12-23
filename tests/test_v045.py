from fastapi.testclient import TestClient
from app.main import app
from pathlib import Path

def test_import_pickers_and_default_target():
    html=TestClient(app).get('/').text
    assert 'id="pickfiles"' in html and 'id="pickfolder"' not in html
    assert 'id="ifiles"' in html and 'id="ifolder"' not in html
    assert 'id="importtarget"' in html and 'id="queuecount"' in html
    js=(Path(__file__).resolve().parents[1]/'app/static/app.js').read_text()
    assert "fillImportCascade" in js and "contextualReport()" in js
    assert all(f'id="{key}"' in html for key in ("importorg","importfield","importwell","importopid","importstage","importsection"))
    assert "__passport__" not in js
    assert "add(k+':ops'" not in js

def test_manual_form_requires_report_date_and_number():
    html=TestClient(app).get('/').text
    assert 'id="hreport" required' in html
    assert 'id="hreportdate" type="date" required' in html
    assert 'id="hsave">Создать объект' in html
    assert 'id="kind"' in html and 'id="singlemode"' not in html
    assert 'id="chainmode"' not in html and 'id="hop"' not in html
