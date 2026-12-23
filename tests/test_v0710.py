"""Deletion by selected document association, including stale PDF protection."""
import os
from datetime import date
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core import service,scoped_delete,workflow,stage_templates as st,report_pdf
from app.imports import store,review
from app.main import app
from tests.test_v077 import payload

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_document_row_deletion_is_scoped(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    c=TestClient(app);tag='delete-docs-'+str(uuid4())
    org=service.create_object('organization',tag)
    field=service.create_object('field','field',org)
    well=service.create_object('well','01',field,pad='A')
    other=service.create_object('well','02',field,pad='A')
    op1=service.create_object('operation','A',well)
    op2=service.create_object('operation','A',other)
    date_=date(2026,1,1)
    rid=service.create_object('report','R',well,object_date=date_)
    rid2=service.create_object('report','R',other,object_date=date_)
    def archive(w):
        with ZipFile(BytesIO(c.get(f'/api/wells/{w}/input-documents/archive').content)) as z:
            return set(z.namelist())
    def remove(kind,key):
        url=f'/api/maintenance/delete-plan/{kind}/{key}'
        plan=c.get(url).json()
        response=c.post(url,json={'confirmation':'УДАЛИТЬ','token':plan['token']})
        assert response.status_code==200,response.text
    try:
        # Same immutable water and PDF bytes referenced by different wells.
        raw=payload(tag)
        w1=c.post(f'/api/water-history?well_id={well}',files={'file':('water.xlsx',raw)}).json()['id']
        w2=c.post(f'/api/water-history?well_id={other}',files={'file':('water.xlsx',raw)}).json()['id']
        pdf=st.demo_pdf('Shared PDF')
        report_pdf.attach(rid,pdf,'lab.pdf')
        report_pdf.attach(rid2,pdf,'lab.pdf')
        old=c.get(f'/api/reports/{rid}/pdf').json()['document_id']
        s1=workflow.attach_bytes(well,op1,'passport.pdf',pdf,'water',0,'')['id']
        s2=workflow.attach_bytes(other,op2,'passport.pdf',pdf,'water',0,'')['id']
        workbook=load_workbook(BytesIO(st._lab_demo('report')[1]))
        for j,v in enumerate([tag,'field','01','A','R',date_,date_,'test',85],1):
            workbook['Паспорт'].cell(3,j,v)
        out=BytesIO();workbook.save(out)
        job=store.store(out.getvalue(),'report.xlsx',purpose='report')['job_id']
        review.assign(job,rid,'report',True,preserve_existing=True)
        assert archive(well)=={'water.xlsx','report.xlsx','lab.pdf','passport.pdf'}
        remove('water_registry_file',w1)
        assert archive(well)=={'report.xlsx','lab.pdf','passport.pdf'}
        assert c.get(f'/api/water-history/{w2}/original').content==raw
        remove('stage_file',s1)
        assert archive(well)=={'report.xlsx','lab.pdf'}
        assert c.get(f'/api/stage-files/{s2}').content==pdf
        remove('upload',job)
        assert archive(well)=={'lab.pdf'}
        assert c.get(f'/api/reports/{rid}/preview/documents').json()['documents']==[]
        newpdf=st.demo_pdf('A new version')
        report_pdf.attach(rid,newpdf,'new.pdf',replace=True)
        url=f'/api/reports/{rid}/pdf/detach'
        assert c.post(url,json={'confirmation':'УДАЛИТЬ','expected_document_id':old}).status_code==422
        assert report_pdf.read(rid)[1]==newpdf
        current=c.get(f'/api/reports/{rid}/pdf').json()['document_id']
        assert c.post(url,json={'confirmation':'УДАЛИТЬ','expected_document_id':current}).status_code==200
        assert c.get(f'/api/reports/{rid}/pdf').json()['attached'] is False
        assert c.get(f'/api/wells/{well}/input-documents/archive').status_code==404
        assert c.get(f'/api/wells/{well}/lab-documents/archive').status_code==404
        assert archive(other)=={'water.xlsx','lab.pdf','passport.pdf'}
        assert report_pdf.read(rid2)[1]==pdf
        assert c.get(f'/api/stage-files/{s2}').content==pdf
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
