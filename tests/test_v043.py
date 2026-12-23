"""PDF and chart-source regression tests. PostgreSQL cases roll back and use tmp originals."""
from datetime import date
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import os,runpy,uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert,select,text
from app.main import app
from app.core import charts,report_pdf,schema as s
from app.imports import review


def sample_pdf(label='Test'):
    # Minimal syntactically valid one-page PDF with an explicit cross-reference table.
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>']
    stream=f'BT /F1 12 Tf 20 100 Td ({label}) Tj ET'.encode('ascii')
    objects.extend([b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'])
    out=bytearray(b'%PDF-1.4\n');offsets=[]
    for i,ob in enumerate(objects,1):offsets.append(len(out));out.extend(f'{i} 0 obj\n'.encode()+ob+b'\nendobj\n')
    xref=len(out);out.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
    for off in offsets:out.extend(f'{off:010d} 00000 n \n'.encode())
    out.extend(f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode());return bytes(out)


def test_pdf_validation():
    pdf=sample_pdf();assert report_pdf.check_pdf(pdf,'../test.pdf')=='test.pdf'
    for payload,name in [(b'not PDF','x.pdf'),(pdf,'x.xlsx'),(b'%PDF-1.4 incomplete','x.pdf')]:
        with pytest.raises(ValueError):report_pdf.check_pdf(payload,name)


def test_pdf_api_contract(monkeypatch):
    pdf=sample_pdf();calls=[];c=TestClient(app)
    def attach(r,b,n,replace):
        report_pdf.check_pdf(b,n);calls.append((r,b,n,replace));return {'ok':True}
    monkeypatch.setattr(report_pdf,'attach',attach)
    monkeypatch.setattr(report_pdf,'metadata',lambda r:{'id':12,'name':'Отчёт.pdf','byte_size':len(pdf)} if r==8 else None)
    monkeypatch.setattr(report_pdf,'read',lambda r:('Отчёт.pdf',pdf) if r==8 else (_ for _ in ()).throw(FileNotFoundError()))
    monkeypatch.setattr(report_pdf,'detach',lambda r,expected_document_id=None:{'ok':True})
    assert c.post('/api/reports/8/pdf',files={'file':('a.pdf',pdf,'application/pdf')}).status_code==200
    assert calls==[(8,pdf,'a.pdf',False)]
    assert c.post('/api/reports/8/pdf',files={'file':('a.pdf',b'bad','application/pdf')}).status_code==422
    assert c.get('/api/reports/9/pdf').json()['attached'] is False
    assert c.get('/api/reports/8/pdf').json()['attached'] is True
    r=c.get('/api/reports/8/pdf/view');assert r.content==pdf and r.headers['content-type']=='application/pdf' and r.headers['content-disposition'].startswith('inline;')
    assert c.get('/api/reports/8/pdf/view?download=true').headers['content-disposition'].startswith('attachment;')
    assert c.get('/api/reports/9/pdf/view').status_code==404
    assert c.post('/api/reports/8/pdf/detach',json={'confirmation':'yes'}).status_code==422
    assert c.post('/api/reports/8/pdf/detach',json={'confirmation':'УДАЛИТЬ'}).status_code==200


def test_journal_breakdown_presets_and_missing():
    rows=[dict(job_id=1,original_name='journal.xlsx',sheet='Журнал',row=3,values={'well':'001','test_number':'T1','series':'R1','времядо600сп(мин)':15,'времядо400сп(мин)':30,'времядо200сп(мин)':45,'времядо100сп(мин)':60}),dict(job_id=1,original_name='journal.xlsx',sheet='Журнал',row=4,values={'well':'001','test_number':'T2','времядо100сп(мин)':None,'времядо600сп(мин)':0})]
    for n,v in [(600,15),(400,30),(200,45),(100,60)]:
        result=charts.build_journal_breakdown({'rows':rows,'notes':[]},n);assert result['curves'][0]['points'][0][1]==v
        assert result['records'][0]['method']=='зарегистрировано в журнале'
        assert len(result['curves'])==(2 if n==600 else 1)
    assert charts.build_journal_breakdown({'rows':rows,'notes':[]},100)['records'][1]['break_min'] is None
    with pytest.raises(ValueError):charts.build_journal_breakdown({'rows':rows,'notes':[]},250)


def test_journal_chart_api_distinct_source(monkeypatch):
    seen=[]
    monkeypatch.setattr(charts,'journal_breakdown',lambda f,r:seen.append((f,r)) or {'rows':[],'notes':[]})
    c=TestClient(app)
    r=c.post('/api/charts',json={'kind':'breakdown','breakdown_source':'journal','threshold':100,'field_id':1,'report_id':2});assert r.status_code==200 and seen==[(1,2)]
    assert c.post('/api/charts',json={'kind':'breakdown','breakdown_source':'journal','threshold':111}).status_code==422


def test_section_routes_and_migration(monkeypatch):
    assert review.routes('report','water') and review.routes('report','hydration')
    assert review.routes('sst','sst') and not review.routes('stability','sst')
    assert not review.routes('journal','experiments') and review.routes('journal','documents')
    import alembic.op
    sql=[];monkeypatch.setattr(alembic.op,'execute',sql.append)
    m=runpy.run_path(str(Path(__file__).parents[1]/'alembic/versions/0008_report_pdf.py'))
    assert m['down_revision']=='0007';m['upgrade']();assert sql==['GRANT UPDATE (document_id) ON core.lab_report TO grp_app']


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_pdf_per_report_and_section_states(tmp_path,monkeypatch):
    from app.core.db import engine
    from app.core import maintenance
    token='TEST-'+uuid.uuid4().hex;pdf1=sample_pdf(token);pdf2=sample_pdf(token+'b')
    monkeypatch.setenv('ORIGINALS_DIR',str(tmp_path))
    with engine().connect() as c:
        tx=c.begin()
        class Proxy:
            @contextmanager
            def begin(self):yield c
            @contextmanager
            def connect(self):yield c
        monkeypatch.setattr(report_pdf,'engine',lambda:Proxy());monkeypatch.setattr(maintenance,'engine',lambda:Proxy())
        def add(t,**kw):return c.execute(insert(t).values(**kw).returning(t.c.id)).scalar_one()
        try:
            org=add(s.organization,name=token);field=add(s.field,organization_id=org,name=token);well=add(s.well,field_id=field,number='001',pad='15')
            r1=add(s.lab_report,well_id=well,report_number='90',report_date=date(2024,7,23));r2=add(s.lab_report,well_id=well,report_number='90',report_date=date(2024,7,24))
            assert review.section_states(c,[r1,r2])[r1]['pdf']['state']=='empty'
            report_pdf.attach(r1,pdf1,'first.pdf');report_pdf.attach(r2,pdf2,'second.pdf')
            assert report_pdf.read(r1)==('first.pdf',pdf1) and report_pdf.read(r2)==('second.pdf',pdf2)
            with pytest.raises(ValueError):report_pdf.attach(r1,pdf2,'replaced.pdf')
            report_pdf.attach(r1,pdf2,'replaced.pdf',True)
            assert report_pdf.read(r1)==('replaced.pdf',pdf2) and report_pdf.read(r2)==('second.pdf',pdf2)
            # Prepare one real route count and one invalid source in STAGING.
            digest=sha256(token.encode()).hexdigest();d=add(s.document,sha256=digest,byte_size=1,format='xlsx',storage_key=digest+'.xlsx')
            u=add(s.document_upload,document_id=d,original_name='hydration.xlsx');j=add(s.import_job,upload_id=u,status='validated',template='lab_series')
            c.execute(insert(s.job_assignment).values(job_id=j,report_id=r1,purpose='hydration',confirmed=True))
            add(s.candidate,job_id=j,target='summary',value={'candidates':1},status='review');add(s.candidate,job_id=j,target='hydration_curve',value={'target':'hydration_curve'},status='review')
            states=review.section_states(c,[r1,r2]);assert states[r1]['pdf']['state']=='available' and states[r1]['hydration']=={'state':'available','count':1} and states[r2]['hydration']['state']=='empty'
            assert states[r1]['sst']['state']=='empty';report_pdf.detach(r1);assert report_pdf.metadata(r1) is None and report_pdf.read(r2)[1]==pdf2
            # 0012 removes the replaced original, preserving the shared PDF.
            assert [p.read_bytes() for p in tmp_path.glob('*.pdf')]==[pdf2]
            assert maintenance.delete_report(r2)['ok']
            assert c.execute(text("SELECT has_column_privilege('grp_viewer','core.lab_report','document_id','UPDATE')")).scalar_one() is False
        finally:tx.rollback()
