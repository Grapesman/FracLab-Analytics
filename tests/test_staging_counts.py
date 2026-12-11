"""Regression: candidate buffers must not be written twice, with or without issues."""
from contextlib import contextmanager
from io import BytesIO
import os
import pytest
from openpyxl import Workbook
from sqlalchemy import select, func
from app.core.db import engine
from app.core import schema as s
from app.imports import store

@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
@pytest.mark.parametrize('bad_value',[False,True])
def test_exact_staging_counts(tmp_path,monkeypatch,bad_value):
    w=Workbook(); sheet=w.active
    sheet.append(['Ramp NO','Cycle No','Ramp Step No','Elapsed Time(min)','Sample Temp (°C)','Shear Rate(1/s)','Viscosity (mPa.s)'])
    for i in range(131):
        sheet.append([1,1,0,i+1,90,100,'invalid' if bad_value and i==5 else 500-i])
    b=BytesIO();w.save(b);payload=b.getvalue()
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def connect(self):yield conn
            @contextmanager
            def begin(self):yield conn
        monkeypatch.setattr(store,'engine',lambda:Proxy())
        try:
            r=store.store(payload,'counts.xlsx');job=r['job_id']
            assert r['candidates']==131
            assert r['errors']==int(bad_value)
            assert store.details(job,'values',0,1)['total']==131
            assert store.details(job,'raw',0,1)['total']==r['rows']
            assert store.details(job,'summary',0,1)['total']==1
            assert store.details(job,'issues',0,1)['total']==r['errors']+r['warnings']
            rows=store.details(job,'values',0,200)['rows']
            assert len({(x['sheet'],x['row'],x['target']) for x in rows})==131
            assert store.store(payload,'counts-renamed.xlsx')['duplicate']
        finally:tx.rollback()
