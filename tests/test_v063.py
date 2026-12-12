"""Display aliases and explicit, guarded empty-branch cleanup."""
from contextlib import contextmanager
from datetime import date
import os,uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert,select,update
from app.main import app
from app.core import maintenance as m,service as svc,schema as s


def test_display_name_and_empty_branch_api(monkeypatch):
    seen=[]
    monkeypatch.setattr(svc,'save_display_name',lambda *args: seen.append(args) or {'ok':True})
    monkeypatch.setattr(m,'preview_empty_branch',lambda *args: {'allowed':True,'objects':[],'token':'a'*64})
    monkeypatch.setattr(m,'delete_empty_branch',lambda *args: seen.append(args) or {'ok':True,'deleted':3})
    c=TestClient(app)
    assert c.put('/api/objects/organization/1/display-name',json={'value':'Отдел А'}).status_code==200
    assert c.put('/api/objects/organization/1/display-name',json={'value':'a'*251}).status_code==422
    assert c.get('/api/objects/organization/1/empty-branch').json()['allowed']
    assert c.post('/api/objects/organization/1/delete-empty-branch',json={'confirmation':'yes','token':'a'*64}).status_code==422
    assert c.post('/api/objects/organization/1/delete-empty-branch',json={'confirmation':'УДАЛИТЬ','token':'wrong'}).status_code==422
    assert c.post('/api/objects/organization/1/delete-empty-branch',json={'confirmation':'УДАЛИТЬ','token':'a'*64}).json()['deleted']==3
    assert seen==[('organization',1,'Отдел А'),('organization',1,'a'*64)]
    def refused(*args):raise ValueError('Состав ветки изменился.')
    monkeypatch.setattr(m,'delete_empty_branch',refused)
    assert c.post('/api/objects/organization/1/delete-empty-branch',json={'confirmation':'УДАЛИТЬ','token':'a'*64}).status_code==409


@pytest.mark.parametrize('kind',['report','operation','fake'])
def test_branch_allowlist(kind):
    with pytest.raises(ValueError):m.empty_branch_plan(None,kind,1)


def test_branch_plan_detects_children_notes_and_linked_data():
    # Exercise plan with deterministic SQLAlchemy result fixtures, including each guard.
    tables={s.organization.fullname:[{'id':1,'name':'Manual'}],s.field.fullname:[{'id':2,'name':'Field'}],s.well.fullname:[{'id':3,'number':'1','pad':'2'}]}
    counts={t.fullname:0 for t in (s.lab_report,s.frac_operation,s.document_upload,s.journal_test)}
    class Result:
        def __init__(self,rows=None,count=None):self.rows=rows;self.count=count
        def mappings(self):return self.rows
        def scalar_one(self):return self.count
    class Conn:
        def execute(self,q):
            name=q.get_final_froms()[0].fullname
            return Result(rows=tables[name]) if name in tables else Result(count=counts[name])
    c=Conn();p=m.empty_branch_plan(c,'organization',1)
    assert p['allowed'] and [(x['kind'],x['id']) for x in p['objects']]==[('organization',1),('field',2),('well',3)]
    assert p==m.empty_branch_plan(c,'organization',1,lock=True)
    for key in counts:
        counts[key]=1;assert not m.empty_branch_plan(c,'organization',1)['allowed'];counts[key]=0
    tables[s.well.fullname][0]['description']='Keep me'
    assert not m.empty_branch_plan(c,'organization',1)['allowed']
    tables[s.well.fullname][0]['description']=None;tables[s.well.fullname][0]['display_name']='Custom'
    assert m.empty_branch_plan(c,'organization',1)['token']!=p['token']


def test_delete_empty_branch_requires_current_preview(monkeypatch):
    class Conn:
        def execute(self,*a):raise AssertionError('No deletion must be attempted')
    class Proxy:
        @contextmanager
        def begin(self):yield Conn()
    monkeypatch.setattr(m,'engine',lambda:Proxy())
    monkeypatch.setattr(m,'empty_branch_plan',lambda *a,**k:{'allowed':False,'token':'t','objects':[]})
    with pytest.raises(ValueError,match='связанные'):m.delete_empty_branch('organization',1,'t')
    monkeypatch.setattr(m,'empty_branch_plan',lambda *a,**k:{'allowed':True,'token':'new','objects':[]})
    with pytest.raises(ValueError,match='изменился'):m.delete_empty_branch('organization',1,'old')


@pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES')!='1',reason='Requires real migrated PostgreSQL')
def test_empty_branch_and_display_names_postgres(monkeypatch):
    from app.core.db import engine
    from app.core import passport_choice as pc
    tag='TEST-'+uuid.uuid4().hex
    with engine().connect() as conn:
        tx=conn.begin()
        class Proxy:
            @contextmanager
            def begin(self):
                with conn.begin_nested():yield conn
        monkeypatch.setattr(m,'engine',lambda:Proxy());monkeypatch.setattr(svc,'engine',lambda:Proxy())
        def make(org,number=None):
            return svc.write_hierarchy(conn,svc.prepare_hierarchy(organization=org,field='F',well='1',pad='2',report_number=number,report_date=date(2024,1,1) if number else None))
        try:
            empty=make(tag+' old');active=make(tag+' actual','R1');oid=empty['organization']['id'];wid=empty['well']['id'];rid=active['report']['id']
            assert svc.save_display_name('organization',active['organization']['id'],'Custom')['display_name']=='Custom'
            assert svc.save_display_name('report',rid,'My report')['display_name']=='My report'
            assert pc.identity(conn,rid)['organization']==tag+' actual' and pc.identity(conn,rid)['report_number']=='R1'
            assert not m.empty_branch_plan(conn,'organization',active['organization']['id'])['allowed']
            plan=m.empty_branch_plan(conn,'organization',oid);assert plan['allowed'] and len(plan['objects'])==3
            svc.save_display_name('well',wid,'New label')
            with pytest.raises(ValueError,match='изменился'):m.delete_empty_branch('organization',oid,plan['token'])
            svc.save_note('well',wid,'description','Important')
            assert not m.empty_branch_plan(conn,'organization',oid)['allowed']
            svc.save_note('well',wid,'description','')
            plan=m.empty_branch_plan(conn,'organization',oid)
            assert m.delete_empty_branch('organization',oid,plan['token'])['deleted']==3
            assert conn.execute(select(s.organization.c.id).where(s.organization.c.id==oid)).first() is None
            assert conn.execute(select(s.lab_report.c.id).where(s.lab_report.c.id==rid)).scalar_one()==rid
            assert conn.execute(select(s.event.c.id).where(s.event.c.action=='delete_empty_branch',s.event.c.entity=='organization',s.event.c.entity_id==oid)).first()
            assert svc.save_display_name('report',rid,'')['display_name'] is None
            # The deleted manual branch can be recreated, without touching another report.
            new=make(tag+' old');assert new['organization']['id']!=oid
        finally:tx.rollback()
