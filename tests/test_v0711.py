"""Per-file diagnostics and audited content review for original documents."""
import os
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from io import BytesIO
from sqlalchemy import select

from app.core import document_review, report_pdf, schema as s, scoped_delete, service, water_registry, workflow, stage_templates as st
from app.core.db import engine
from app.main import app
from app.imports import review
from tests.test_v077 import payload


def test_review_is_bound_to_current_document_and_api(monkeypatch):
    state={'decision':'approved','document_id':10,'reviewed_at':None}
    assert document_review.current(state,10)['decision']=='approved'
    assert document_review.current(state,11)['decision'] is None
    calls=[]
    def save(*args):
        if args[0] not in document_review.TARGETS:
            raise ValueError('Неизвестный тип документа.')
        calls.append(args)
        return {'ok':True,'content_review':{'decision':args[2],'document_id':args[3]}}
    monkeypatch.setattr(document_review,'save',save)
    c=TestClient(app)
    response=c.post('/api/document-reviews/water_registry_file/9',json={'decision':'approved','expected_document_id':10})
    assert response.status_code==200 and calls==[('water_registry_file',9,'approved',10)]
    assert c.post('/api/document-reviews/water_registry_file/9',json={'decision':'approved','expected_document_id':0}).status_code==422
    assert c.post('/api/document-reviews/water_registry_file/9',json={'decision':'invalid','expected_document_id':10}).status_code==422
    assert c.post('/api/document-reviews/report_pdf/9',json={'decision':'approved','expected_document_id':10}).status_code==422


def test_all_original_associations_have_review_targets():
    assert set(document_review.TARGETS)=={'water_registry_file','stage_file'}
    for table,entity in document_review.TARGETS.values():
        assert 'document_id' in table.c and entity


def test_per_file_disclosure_and_separate_diagnostics_contract():
    root=Path(__file__).parents[1]
    workflow_js=(root/'app/static/workflow.js').read_text()
    app_js=(root/'app/static/app.js').read_text()
    water_js=(root/'app/static/requirements.js').read_text()
    css=(root/'app/static/style.css').read_text()
    assert "el('details','document-issue-item document-issue-details')" in workflow_js
    assert "el('summary','document-issue-head')" in workflow_js
    assert 'Требуется проверка содержимого' not in workflow_js
    assert "group.addEventListener('toggle'" in workflow_js
    assert 'documentReviewActions' in workflow_js and 'documentReviewActions' in water_js
    assert "diagnostics.id='engineering-diagnostics'" in app_js
    assert 'documentReviewBlock' not in app_js
    assert 'parentFolderKinds.has(n.kind)' in app_js
    assert 'children(content,n,true);await parentDocumentsView(content,n,token)' in app_js
    assert '.diagnostics-panel' in css and '.document-issue-details[open]' in css
    assert 'transform:rotate(45deg)' in css and 'transform:rotate(135deg)' in css


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires PostgreSQL')
def test_document_content_review_persistence_and_replacement(monkeypatch,tmp_path):
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    c=TestClient(app);tag='content-review-'+str(uuid4())
    org=service.create_object('organization',tag)
    field=service.create_object('field','field',org)
    well=service.create_object('well','01',field,pad='A')
    op=service.create_object('operation','A',well)
    rid=service.create_object('report','R',well,object_date=date(2026,1,10))
    try:
        report_pdf.attach(rid,st.demo_pdf('Review this PDF'),'review.pdf')
        pdf=c.get('/api/reports/'+str(rid)+'/pdf').json()
        assert 'content_review' not in pdf
        with engine().connect() as conn:
            assert review.section_states(conn,[rid])[rid]['pdf']['state']=='available'

        water_id=water_registry.upload(UploadFile(filename='water.xlsx',file=BytesIO(payload(tag))),well_id=well)['id']
        water=next(f for f in water_registry.listing(well)['files'] if f['id']==water_id)
        document_review.save('water_registry_file',water_id,'approved',water['document_id'])
        water=next(f for f in water_registry.listing(well)['files'] if f['id']==water_id)
        assert water['content_review']['decision']=='approved'

        stage_id=workflow.attach_bytes(well,op,'original.csv',b'header\n1','water',0,'')['id']
        with engine().connect() as conn:
            stage_document_id=conn.execute(select(s.stage_file.c.document_id).where(s.stage_file.c.id==stage_id)).scalar_one()
        document_review.save('stage_file',stage_id,'approved',stage_document_id)
        stage=next(f for f in service.read_tree()['objects']['stage_files'] if f['id']==stage_id)
        assert stage['content_review']['decision']=='approved'

        pdf_stage_id=workflow.attach_bytes(well,op,'original.PDF',st.demo_pdf('Stage PDF'),'water',0,'')['id']
        pdf_stage=next(f for f in service.read_tree()['objects']['stage_files'] if f['id']==pdf_stage_id)
        assert pdf_stage['format']=='pdf'
        assert pdf_stage['content_review']['decision']=='approved'
        assert pdf_stage['content_review']['automatic'] is True
        response=c.post('/api/document-reviews/stage_file/'+str(pdf_stage_id),json={'decision':'pending','expected_document_id':pdf_stage['document_id']})
        assert response.status_code==422
        assert next(f for f in service.read_tree()['objects']['stage_files'] if f['id']==pdf_stage_id)['content_review']['decision']=='approved'

        txt_id=workflow.attach_bytes(well,op,'log.TXT',b'Stage log','water',0,'')['id']
        txt=next(f for f in service.read_tree()['objects']['stage_files'] if f['id']==txt_id)
        assert txt['format']=='txt' and txt['content_review']['automatic'] is True
        assert txt['content_review']['decision']=='approved'
        assert c.post('/api/document-reviews/stage_file/'+str(txt_id),json={'decision':'pending','expected_document_id':txt['document_id']}).status_code==422
        assert next(f for f in service.read_tree()['objects']['stage_files'] if f['id']==txt_id)['content_review']['decision']=='approved'

        old=pdf['document_id']
        report_pdf.attach(rid,st.demo_pdf('Replacement PDF'),'replacement.pdf',replace=True)
        replacement=c.get('/api/reports/'+str(rid)+'/pdf').json()
        assert replacement['document_id']!=old and 'content_review' not in replacement
        response=c.post('/api/document-reviews/report_pdf/'+str(rid),json={'decision':'approved','expected_document_id':old})
        assert response.status_code==422
        with engine().connect() as conn:
            assert review.section_states(conn,[rid])[rid]['pdf']['state']=='available'
    finally:
        scoped_delete.remove('organization',org,scoped_delete.preview('organization',org)['token'])
