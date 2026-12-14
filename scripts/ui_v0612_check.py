"""Report overview smoke test (Chromium; mock API, no database writes)."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, os, re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.12')
sections={k:{'state':s,'count':int(s!='empty')} for k,s in [('water','reviewed'),('recipes','reviewed'),('chem','reviewed'),('hydration','available'),('temperature','available'),('sst','empty'),('stability','empty'),('rcp','empty'),('experiments','available'),('pdf','available'),('documents','reviewed')]}
fixture={'objects':{'organization':[{'id':1,'name':'Общество'}],'field':[{'id':2,'organization_id':1,'name':'Месторождение'}],'well':[{'id':3,'field_id':2,'number':'701','pad':'7'},{'id':4,'field_id':2,'number':'702','pad':'7'}],'operation':[{'id':1,'well_id':4,'operation_key':'1'}],'report':[{'id':42,'well_id':3,'report_number':'DEMO-01','report_date':'2024-02-10','formation_temp_c':89,'revision_no':1,'sections':sections},{'id':43,'well_id':4,'report_number':'DEMO-02','report_date':'2024-02-11','formation_temp_c':90,'revision_no':1,'sections':{k:{'state':'empty','count':0} for k in sections}}]},'counts':{}}
mock=r'''window.fetch=async (url,opts={})=>{let result={rows:[],documents:[],total:0};if(url==='/api/tree')result=structuredClone(fixture);else if(url==='/api/reports/42/pdf')result={attached:true,name:'report.pdf',size:1024};else if(url==='/api/reports/43/pdf')result={attached:false};return {ok:true,status:200,json:async()=>result};};'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820});page.set_default_timeout(7000)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content='const fixture='+json.dumps(fixture)+';'+mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for()
    content=page.locator('#content')
    page.evaluate("select('report:42')")
    assert content.locator('h2').inner_text()=='Отчёт № DEMO-01 · 2024-02-10'
    assert content.locator('.properties').count()==0
    assert content.get_by_role('button',name='Открыть PDF отчёт',exact=True).count()==0
    assert content.get_by_role('button',name='Прикрепить PDF отчёт',exact=True).count()==0
    assert content.get_by_text('Разделы и объекты',exact=True).count()==0
    assert content.get_by_text('Импортированные данные отчёта.',exact=False).count()==0
    assert content.locator('.section-tile').count()==11
    assert content.locator('.section-tile.section-empty').count()==3
    assert content.get_by_role('button',name='Изменить название в дереве').is_visible()
    assert content.get_by_role('button',name='Удалить объект').is_visible()
    assert content.locator('.report-operation').count()==0
    if os.environ.get('GRP_REPORT_PREVIEW'):page.screenshot(path=os.environ['GRP_REPORT_PREVIEW'])
    content.get_by_role('button',name='Добавить файлы исследования').click();assert page.locator('#importmodal').is_visible();assert page.locator('#importreport').input_value()=='42';page.locator('#iclose').click()
    content.locator('.section-tile').filter(has_text='Лабораторный отчёт PDF').click();content.locator('iframe.report-pdf-frame').wait_for();assert content.get_by_role('button',name='Заменить PDF').is_visible()
    page.evaluate("select('report:42')");content.locator('.section-tile').filter(has_text='Состав воды').click();assert page.evaluate('selected')=='report:42:water'
    page.evaluate("select('report:43')");assert content.locator('.section-tile.section-empty').count()==11;assert content.locator('.report-operation').count()==1
    content.locator('.section-tile').filter(has_text='Лабораторный отчёт PDF').click();content.get_by_role('button',name='Прикрепить PDF',exact=True).wait_for()
    assert not errors,errors;browser.close()
print('PASS: report overview, no duplicate links or properties, all tiles, import target, PDF present/absent, optional operation preserved')
