"""Regression checks for the section-status data contract."""
from io import BytesIO
from datetime import date
from pathlib import Path
from uuid import uuid4
import os
import pytest
from fastapi import UploadFile,HTTPException
from openpyxl import load_workbook
from sqlalchemy import insert
from app.core import schema as s,service,stage_templates as st,water_registry as wr,workflow,scoped_delete
from app.core.db import engine
from app.imports import store,review

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_tree_water_diagnostics_and_rejected_operation_scope(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    org=service.create_object('organization','status-'+str(uuid4()))
    field=service.create_object('field','field',org)
    well=service.create_object('well','01',field)
    op=service.create_object('operation','A',well)
    try:
        raw=(Path(__file__).parents[1]/'app/reference/water_history_demo.xlsx').read_bytes()
        result=wr.upload(UploadFile(filename='history.xlsx',file=BytesIO(raw)),well_id=well)
        with pytest.raises(HTTPException):
            workflow.attach_bytes(well,op,'broken.xlsx',b'bad file','water',0,'Испытания материалов')
        tree=service.read_tree()['objects']
        r=next(r for r in tree['water_registries'] if r['id']==result['id'])
        assert r['well_id']==well and r['row_count']==6 and r['recognized'] is True
        assert r['warnings']>0 and r['outside']>0
        assert any(f['operation_id']==op and int(f['stage'])==0 and f['section']=='water' and f['leaf']=='Испытания материалов' for f in tree['stage_failures'])
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_blocked_lab_source_distinct_from_warning(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    tag='status-'+str(uuid4());org=service.create_object('organization',tag)
    field=service.create_object('field','field',org);well=service.create_object('well','01',field,pad='A')
    rid=service.create_object('report','R',well,object_date=date(2026,1,10))
    try:
        w=load_workbook(BytesIO(st._lab_demo('report')[1]))
        for j,v in enumerate([tag,'field','01','A','R',date(2026,1,10),date(2026,1,10),'test',85],1):w['Паспорт'].cell(3,j,v)
        b=BytesIO();w.save(b)
        job=store.store(b.getvalue(),'report.xlsx',purpose='report')['job_id']
        review.assign(job,rid,'report',True,preserve_existing=True)
        with engine().connect() as c:
            assert review.section_states(c,[rid])[rid]['water']['state']=='available'
        # Simulate integrity damage in the test database only: the candidate
        # count no longer matches the original parsed summary.
        with engine().begin() as c:
            c.execute(insert(s.candidate).values(job_id=job,target='water',value={'target':'water','values':{'name':'TEST','value':1},'status':'review'},status='review'))
            states=review.section_states(c,[rid])[rid]
            assert states['water']['state']=='error'
            assert states['documents']['state']=='error'
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
