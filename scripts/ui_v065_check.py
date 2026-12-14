"""Chromium: compact import, separate template dialog and template download links.
Mocked HTTP API; real download responses are checked separately in tests/test_v065.py.
"""
from pathlib import Path
from playwright.sync_api import sync_playwright
from app.imports.templates import catalog
import json, os, re

root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.5')
fixture={'objects':{'organization':[{'id':1,'name':'Demo'}],'field':[{'id':1,'organization_id':1,'name':'Demo field'}],'well':[{'id':1,'field_id':1,'number':'001','pad':'01'}],'report':[{'id':42,'well_id':1,'report_number':'DEMO-1','report_date':'2026-01-01','sections':{}}],'operation':[]},'counts':{}}
connection={'host':'127.0.0.1','port':5433,'database':'grp','username':'grp_viewer','jdbc':'jdbc:postgresql://127.0.0.1:5433/grp'}
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820},accept_downloads=True);page.set_default_timeout(7000)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(html)
    page.add_style_tag(content=(root/'app/static/style.css').read_text())
    page.add_script_tag(content='const fixture='+json.dumps(fixture)+';const connection='+json.dumps(connection)+';const templates='+json.dumps(catalog(),ensure_ascii=False)+"; window.fetch=async(url)=>({ok:true,json:async()=>url==='/api/tree'?fixture:url==='/api/connection'?connection:url==='/api/import-templates'?templates:{rows:[],total:0}});")
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for()
    page.locator('#dbconnect').click();assert page.evaluate('document.activeElement.id')=='dbtitle';assert page.locator('#dbclose').evaluate("e=>getComputedStyle(e).borderTopColor")=='rgba(0, 0, 0, 0)'
    page.keyboard.press('Tab');assert page.evaluate('document.activeElement.id')=='dbclose';page.keyboard.press('Escape')
    page.locator('#importexcel').click();d=page.locator('#importmodal');d.wait_for()
    assert page.evaluate('document.activeElement.id')=='importtitle';assert page.locator('#queuecount').inner_text()=='Нет выбранных файлов'
    assert d.locator('#pickfiles').is_visible();assert d.locator('#pickfolder,#ifinish,#ihistory').count()==0
    assert d.locator('#istart').is_disabled();assert page.locator('#importreport').input_value()=='42'
    if os.environ.get('GRP_IMPORT_PREVIEW'):page.screenshot(path=os.environ['GRP_IMPORT_PREVIEW'])
    assert page.locator('#templatearchive').get_attribute('href')=='/api/import-templates/archive'
    assert page.locator('#templatearchive').get_attribute('download')=='GRP_templates.zip'
    page.locator('#ifiles').set_input_files([{'name':'hydration.xlsx','mimeType':'application/octet-stream','buffer':b'test'},{'name':'report.pdf','mimeType':'application/pdf','buffer':b'test'}]);assert page.locator('#iqueue .upload-row').count()==2
    page.evaluate("const dt=new DataTransfer();dt.items.add(new File(['test'],'temperature.xlsx'));document.getElementById('dropzone').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:dt}));");assert page.locator('#iqueue .upload-row').count()==3
    page.locator('#opentemplates').click();t=page.locator('#templatemodal');t.wait_for();t.locator('.template-item').first.wait_for();assert t.locator('.template-item').count()==7
    assert page.evaluate('document.activeElement.id')=='templatetitle'
    if os.environ.get('GRP_TEMPLATES_PREVIEW'):page.screenshot(path=os.environ['GRP_TEMPLATES_PREVIEW'])
    for row in catalog():
        link=t.get_by_role('link',name='Скачать '+row['filename'],exact=True)
        assert link.get_attribute('href')=='/api/import-templates/'+row['id']
        assert link.get_attribute('download')==row['filename']
    t.locator('#templateguide summary').click();assert t.get_by_text('Скачайте нужные шаблоны.',exact=False).is_visible()
    t.locator('.template-rules summary').first.click();assert t.get_by_text('Номер отчёта *',exact=True).is_visible()
    page.keyboard.press('Escape');t.wait_for(state='hidden');assert d.is_visible();assert page.locator('#iqueue .upload-row').count()==3;assert page.locator('#importreport').input_value()=='42'
    page.locator('#opentemplates').click();t.wait_for();page.locator('#templateclose').click();t.wait_for(state='hidden');assert d.is_visible()
    page.locator('#iclose').click();d.wait_for(state='hidden')
    page.set_viewport_size({'width':375,'height':700});page.locator('#importexcel').click();assert d.evaluate('e=>e.scrollWidth<=e.clientWidth');assert d.locator('#istart').is_visible()
    page.locator('#opentemplates').click();t.wait_for();assert t.evaluate('e=>e.scrollWidth<=e.clientWidth');page.keyboard.press('Escape');t.wait_for(state='hidden');page.keyboard.press('Escape');d.wait_for(state='hidden')
    page.get_by_role('treeitem',name='Журнал лабораторных испытаний',exact=True).click();page.locator('#importexcel').click();assert page.locator('#importreport').is_hidden();assert page.locator('#drop-title').inner_text()=='Перетащите Excel сюда';assert '.pdf' not in page.locator('#ifiles').get_attribute('accept')
    assert not errors,errors;browser.close()
print('PASS: focus, compact layout, 7 single download links and ZIP link, rules, nested modal, preserved queue/target, narrow window, journal mode')
