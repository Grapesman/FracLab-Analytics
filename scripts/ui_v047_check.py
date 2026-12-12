"""Chromium smoke test for v0.4.7 using a mocked HTTP API, no real DB."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os,re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.4.7')
mock=r'''
window.seen=[];window.fixture={objects:{organization:[],field:[],well:[],operation:[],report:[]},counts:{}};
window.jobs={1:{id:1,template:'report_modern',status:'validated',suggested:'report'},2:{id:2,template:'lab_series',status:'validated',suggested:'hydration'},3:{id:3,template:'journal',status:'validated',suggested:'journal'},4:{id:4,template:'lab_series',status:'validated',suggested:'temperature'}};
window.fetch=async (url,opts={})=>{let result;const path=url.split('?')[0];const fail=detail=>({ok:false,json:async()=>({detail})});
if(path==='/api/tree')result=window.fixture;
else if(path==='/api/import-templates')result=[];
else if(path==='/api/reports/create'){const v=JSON.parse(opts.body);window.seen.push(['create',v]);const o=window.fixture.objects;if(!o.organization.length){o.organization=[{id:1,name:v.organization}];o.field=[{id:1,organization_id:1,name:v.field}];o.well=[{id:1,field_id:1,number:v.well,pad:v.pad}];}const id=o.report.length?43:42;o.report.push({id,well_id:1,report_number:v.report_number,report_date:v.report_date,formation_temp_c:v.formation_temp_c,revision_no:1,sections:{}});result={objects:{organization:{id:1,status:'reused'},field:{id:1,status:'reused'},well:{id:1,status:'reused'},report:{id,status:'created'}}};}
else if(path==='/api/imports'&&opts.method==='POST'){let f=opts.body.get('file').name;window.seen.push(['excel',f,opts.body.get('journal_only')]);const id={'report.xlsx':1,'hydration.xlsx':2,'journal.xlsx':3,'temperature.xlsx':4}[f];if(!id)throw Error('wrong Excel route');result={duplicate:true,job_id:id,template:window.jobs[id].template,status:'validated'};}
else if(path==='/api/imports')result=[];
else if(path==='/api/import-pdf-check'){window.seen.push(['pdf-check',opts.body.get('file').name]);result={ok:true};}
else if(path.endsWith('/check-assignment')){const id=Number(path.split('/')[3]);const a=JSON.parse(opts.body);window.seen.push(['check',id,a]);if(id===1&&a.report_id!==42&&!a.allow_passport_mismatch)result={ok:false,passport_warning:'Паспорт отличается: скважина 701 / 1'};else result={ok:true};}
else if(path.endsWith('/assignment')){const id=Number(path.split('/')[3]);if(opts.method==='PUT'){const a=JSON.parse(opts.body);Object.assign(window.jobs[id],a);window.seen.push(['assign',id,a]);}result=window.jobs[id];}
else if(path==='/api/reports/43/pdf'&&opts.method==='POST'){window.seen.push(['pdf',opts.body.get('file').name,opts.body.get('replace')]);result={ok:true};}
else if(path.includes('/category/'))result={rows:[]};else result={documents:[],rows:[],total:0};return {ok:true,json:async()=>JSON.parse(JSON.stringify(result))};};
'''
def files(names):return [{'name':n,'mimeType':'application/pdf' if n.endswith('pdf') else 'application/octet-stream','buffer':b'test'} for n in names]
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1000,'height':650});page.set_default_timeout(7000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content=mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for();assert page.locator('#importexcel').is_disabled();assert 'Сначала создайте' in page.locator('#importgate').get_attribute('title')
    # Dragging to main cannot bypass the empty DB gate.
    page.evaluate("document.querySelector('main').dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:new DataTransfer()}))")
    assert not page.locator('#importmodal').is_visible()
    page.get_by_role('treeitem',name='Журнал лабораторных испытаний',exact=True).click();page.locator('#importexcel').click();assert page.locator('#importreport').is_hidden();page.locator('#ifiles').set_input_files(files(['journal.xlsx']));page.locator('#istart').click();page.get_by_text('Все файлы сохранены. Можно закрыть окно.').wait_for();assert page.evaluate("seen.some(x=>x[0]==='excel'&&x[2]==='true')");page.locator('#ifinish').click();assert page.locator('#importexcel').is_enabled();page.evaluate("select('root')");assert page.locator('#importexcel').is_disabled()
    page.locator('#create').click();assert page.locator('#hreportdate').input_value()==page.evaluate('todayLocal()');assert page.locator('#hreportdate').evaluate("e=>e.classList.contains('default-value')");assert page.locator('#htemp').get_attribute('placeholder')=='89';assert page.locator('#hpad').get_attribute('required') is not None;assert page.locator('#hreport').input_value()=='';assert not page.locator('#hierarchyform').evaluate('(form)=>form.checkValidity()')
    for k,v in [('horg','Test Org'),('hfield','Test Field'),('hwell','001A'),('hpad','15'),('hreport','T90'),('hreportdate','2024-07-23')]:page.locator('#'+k).fill(v)
    assert not page.locator('#hreportdate').evaluate("e=>e.classList.contains('default-value')");page.locator('#hsave').click();page.locator('#hierarchymodal').wait_for(state='hidden');page.wait_for_function("selected==='report:42' && !document.getElementById('importexcel').disabled");assert page.evaluate("seen.find(x=>x[0]==='create')[1].formation_temp_c")==89
    # Second report on same well: number remains empty; date reset to local today.
    page.locator('#create').click();assert page.locator('#hwell').input_value()=='001A';assert page.locator('#hreport').input_value()=='';assert page.locator('#hreportdate').input_value()==page.evaluate('todayLocal()');page.locator('#hreport').fill('T91');page.locator('#hreportdate').fill('2024-07-24');page.locator('#htemp').fill('90');page.locator('#hsave').click();page.wait_for_function("selected==='report:43'");assert page.evaluate("seen.filter(x=>x[0]==='create')[1][1].formation_temp_c")==90
    # Correct target is the selected report, not auto-created from Excel.
    page.locator('#importexcel').click();assert page.locator('#importreport').input_value()=='43';assert page.locator('#pickfiles').is_visible() and page.locator('#pickfolder').is_visible();page.locator('#ifiles').set_input_files(files(['hydration.xlsx','report.pdf','journal.xlsx','report.xlsx','temperature.xlsx']));assert page.locator('#iqueue .upload-row').count()==5
    page.locator('#istart').click();page.get_by_text('Паспорт не совпадает. Выберите другой отчёт',exact=False).wait_for();assert not page.evaluate("seen.some(x=>['assign','pdf'].includes(x[0]))")
    page.get_by_role('button',name='Пропустить файл report.xlsx из списка').wait_for()
    if os.environ.get('GRP_TEST_SKIP_PASSPORT'):
        page.once('dialog',lambda d:d.accept());page.get_by_role('button',name='Пропустить файл report.xlsx из списка').click();page.locator('#istart').click();page.get_by_text('Проверка завершена. Excel сохранены.',exact=False).wait_for();page.locator('#istart').click();page.get_by_text('Обработано 4 из 4 файлов.',exact=False).wait_for();assert page.evaluate("seen.filter(x=>x[0]==='assign').map(x=>x[1])")==[2,4];assert page.evaluate("seen.filter(x=>x[0]==='pdf').length")==1;page.locator('#ifinish').click();assert not errors,errors;browser.close();print('PASS: skip passport, retain staged original, bind remaining files');raise SystemExit(0)
    page.once('dialog',lambda d:d.dismiss());page.get_by_role('button',name='Подтвердить расхождение').click();assert not page.evaluate("seen.some(x=>['assign','pdf'].includes(x[0]))")
    page.once('dialog',lambda d:d.accept());page.get_by_role('button',name='Подтвердить расхождение').click();page.get_by_text('Проверка завершена. Excel сохранены.',exact=False).wait_for();assert page.locator('#istart').inner_text()=='Привязать к отчёту № T91';assert not page.evaluate("seen.some(x=>['assign','pdf'].includes(x[0]))");assert page.evaluate("seen.filter(x=>x[0]==='excel').length")==5
    if os.environ.get('GRP_IMPORT_PREVIEW'):page.screenshot(path=os.environ['GRP_IMPORT_PREVIEW'])
    page.locator('#istart').click();page.get_by_text('Обработано 5 из 5 файлов.',exact=False).wait_for();assert page.evaluate("seen.filter(x=>x[0]==='assign').map(x=>x[1])")==[1,2,4];assert page.evaluate("seen.filter(x=>x[0]==='assign').every(x=>x[2].report_id===43&&x[2].preserve_existing)");assert page.evaluate("seen.filter(x=>x[0]==='pdf')")==[['pdf','report.pdf','false']];assert page.evaluate("seen.filter(x=>x[0]==='assign'&&x[2].allow_passport_mismatch).map(x=>x[1])")==[1]
    assert page.locator('#istart').is_disabled();rect=page.locator('#ifinish').bounding_box();assert rect['y']+rect['height']<=650
    page.locator('#ifinish').click();assert page.evaluate('selected')=='report:43';assert not errors,errors;browser.close()
print('PASS: empty database gate, standalone journals, complete creation, local date/temperature defaults, two reports, explicit mismatch warning, cancel and accept, duplicate staging reuse, explicit binding, PDF routing, close')
