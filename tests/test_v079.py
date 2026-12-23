"""Laboratory originals must stay in the selected well and not include other sections."""
import os
from datetime import date
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core import service, scoped_delete, workflow, stage_templates as st, report_pdf
from app.imports import store, review
from app.main import app
from tests.test_v077 import payload

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_stationary_lab_archive_all_reports_and_no_other_sections(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    c=TestClient(app);tag='lab-archive-'+str(uuid4())
    org=service.create_object('organization',tag)
    field=service.create_object('field','field',org)
    well=service.create_object('well','01',field,pad='A')
    other=service.create_object('well','02',field,pad='A')
    empty=service.create_object('well','03',field)
    op=service.create_object('operation','A',well)
    expected=[]
    try:
        for i in (1,2):
            dt=date(2026,1,i)
            rid=service.create_object('report',str(i),well,object_date=dt)
            workbook=load_workbook(BytesIO(st._lab_demo('report')[1]))
            for j,v in enumerate([tag,'field','01','A',str(i),dt,dt,'test',85],1):
                workbook['Паспорт'].cell(3,j,v)
            out=BytesIO();workbook.save(out);excel=out.getvalue()
            job=store.store(excel,'report.xlsx',purpose='report')['job_id']
            review.assign(job,rid,'report',True,preserve_existing=True)
            pdf=st.demo_pdf('Lab report '+str(i))
            report_pdf.attach(rid,pdf,'lab.pdf')
            expected.extend([excel,pdf])
        external=service.create_object('report','external',other)
        report_pdf.attach(external,st.demo_pdf('Other well'),'other.pdf')
        workflow.attach_bytes(well,op,'passport.pdf',st.demo_pdf('Input passport'),'water',0,'')
        raw=payload(tag)
        assert c.post(f'/api/water-history?well_id={well}',files={'file':('water.xlsx',raw)}).status_code==200
        response=c.get(f'/api/wells/{well}/lab-documents/archive')
        assert response.status_code==200,response.text[:200]
        with ZipFile(BytesIO(response.content)) as z:
            assert set(z.namelist())=={'report.xlsx','report (2).xlsx','lab.pdf','lab (2).pdf'}
            assert sorted(z.read(n) for n in z.namelist())==sorted(expected)
        with ZipFile(BytesIO(c.get(f'/api/wells/{well}/input-documents/archive').content)) as z:
            assert set(z.namelist())=={'report.xlsx','report (2).xlsx','lab.pdf','lab (2).pdf','passport.pdf','water.xlsx'}
        assert c.get(f'/api/wells/{empty}/lab-documents/archive').status_code==404
        assert c.get('/api/wells/999999999/lab-documents/archive').status_code==404
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
