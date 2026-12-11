from fastapi.testclient import TestClient
from app.main import app
from pathlib import Path

def test_import_pickers_and_default_target():
    html=TestClient(app).get('/').text
    assert 'id="pickfiles"' in html and 'id="pickfolder"' in html
    assert 'id="ifiles"' in html and 'id="ifolder" webkitdirectory' in html
    assert 'id="confirmrow"' in html and 'id="queuecount"' in html
    js=(Path(__file__).resolve().parents[1]/'app/static/app.js').read_text()
    assert "sel.value=preferred??contextualReport()" in js
    assert "__passport__" not in js
    assert "add(k+':ops'" not in js

def test_manual_form_requires_report_date_and_number():
    html=TestClient(app).get('/').text
    assert 'id="hreport" required' in html
    assert 'id="hreportdate" type="date" required' in html
    assert 'id="hsave">Создать отчёт' in html
