"""Chromium smoke test for grouped history; uses synthetic API fixtures only."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os,re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.2')
mock=r'''
const base={kind:'excel',template:'report_modern',uploaded_at:'2026-12-11T18:30:00Z',confirmed:true,report_id:42,errors:0,warnings:0,integrity_ok:true,passport_mismatch:{},state:'ok'};
const files=[{...base,job_id:81,name:'report.xlsx',purpose:'report',state:'reviewed',passport_mismatch:{'Скважина':{source:'701',target:'1'}}},{...base,job_id:82,name:'hydration.xlsx',purpose:'hydration'},{...base,kind:'pdf',name:'report.pdf',uploaded_at:'2026-12-11T18:31:00Z'}];
const journal={...base,job_id:83,report_id:null,confirmed:false,template:'journal',purpose:'journal',name:'journal.xlsx',records:6};
const error={...base,job_id:84,report_id:null,confirmed:false,name:'invalid.xlsx',state:'error',errors:1};
const hist={file_count:5,journal_records:6,groups:[{kind:'report',report_id:42,report_number:'1',report_date:'2024-02-10',organization:'ДО',field:'Месторождение',well:'1',pad:'1',uploaded_at:files[2].uploaded_at,first_uploaded_at:files[0].uploaded_at,errors:0,warnings:1,attention:0,files},{kind:'journal',report_id:null,uploaded_at:journal.uploaded_at,errors:0,warnings:0,attention:0,files:[journal]},{kind:'unassigned',uploaded_at:error.uploaded_at,errors:1,warnings:0,attention:1,files:[error]}]};
const tree={objects:{organization:[{id:1,name:'ДО'}],field:[{id:1,organization_id:1,name:'Месторождение'}],well:[{id:1,field_id:1,number:'1',pad:'1'}],operation:[],report:[{id:42,well_id:1,report_number:'1',report_date:'2024-02-10'}]},counts:{}};
window.fetch=async(url)=>{const path=url.split('?')[0];let result={rows:[],total:0};if(path==='/api/tree')result=tree;else if(path==='/api/upload-history')result=hist;else if(path==='/api/imports/84')result={total:1,rows:[{severity:'error',sheet:'Лист1',cell:'A2',message:'Некорректное значение'}]};else if(path==='/api/test-journals/83/rows')result={total:6,rows:Array.from({length:6},(_,i)=>({values:{test_number:String(i+1),well:'701',test_date:'2024-02-10',series:'Тест '+(i+1),'времядо100сп(мин)':30+i,'времядо600сп(мин)':10+i,'вязкостьлинейногогеляпри20грс,ср':30.1,'вязкостьлинейногогеляпри25грс,ср':29.1,'вязкостьлинейногогеляпри30грс,ср':28.1,organization:'Test Org',field:'Test Field',pad:'7',contractor:'Test Lab',test_type:'SWB',formation_temp_c:89,initial_viscosity_mpas:1500,final_viscosity_mpas:50,pump_min:65}}))};else if(path==='/api/reports/42/pdf')result={attached:true,name:'report.pdf',byte_size:123};return {ok:true,json:async()=>JSON.parse(JSON.stringify(result))};};
'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820});page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content=mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for()
    page.evaluate("select('imports')");page.locator('.history-group').first.wait_for();assert page.locator('.history-group').count()==3
    group=page.locator('.history-group').first;assert not group.evaluate('(e)=>e.open');group.locator('summary.history-summary').click();assert group.locator('.history-file').count()==3
    assert group.get_by_text('report.pdf',exact=True).is_visible();assert group.locator('a,button,.history-file-issues').count()==0;assert page.locator('#jobdetail').count()==0;assert page.get_by_text('Журнал ошибок',exact=True).count()==0
    assert '10.02.2024' in group.inner_text() and '11.12.2026' in group.inner_text();assert 'STAGING' not in page.locator('#content').inner_text()
    if os.getenv('GRP_HISTORY_PREVIEW'):page.screenshot(path=os.environ['GRP_HISTORY_PREVIEW'])
    g=page.locator('.history-group').last;g.locator('summary.history-summary').click();g.get_by_text('Есть ошибки',exact=False).wait_for();assert g.locator('.history-file-issues').count()==0
    page.evaluate("openJobDiagnostics(84,'issues')");page.get_by_text('Некорректное значение').wait_for();assert page.locator('.history-group').count()==0
    page.get_by_role('button',name='Вернуться в журнал загрузок').click();page.locator('.history-group').first.wait_for();assert page.locator('#jobdetail').count()==0
    page.evaluate("select('journal')");page.locator('.journal-table').wait_for();assert page.locator('.journal-table tbody tr').count()==6
    for temp in (20,25,30):page.get_by_text(f'Вязкость линейного геля при {temp} °C, сП',exact=True).wait_for()
    assert page.get_by_text('Тест 6',exact=True).is_visible();assert page.get_by_role('link',name='Скачать загруженный Excel').get_attribute('href')=='/api/imports/83/original';assert page.locator('.journal-table-wrap').evaluate('e=>e.scrollWidth>e.clientWidth')
    assert page.locator('.journal-table .journal-sticky').first.evaluate('e=>getComputedStyle(e).position')=='sticky';assert page.locator('.journal-table-wrap').evaluate('e=>e.getBoundingClientRect().right<=document.querySelector("main").getBoundingClientRect().right')
    assert page.locator('.water-issues').evaluate('e=>!!(document.querySelector(".journal-table").compareDocumentPosition(e)&Node.DOCUMENT_POSITION_FOLLOWING)');assert page.get_by_text('Импорт журналов испытаний',exact=True).count()==0
    page.locator('#importexcel').click();assert page.locator('#importreport').is_hidden();assert page.locator('#importtitle').inner_text()=='Импорт файлов';page.locator('#iclose').click()
    if os.getenv('GRP_JOURNAL_PREVIEW'):page.screenshot(path=os.environ['GRP_JOURNAL_PREVIEW'])
    page.evaluate("tree.objects.report=[];load()")
    page.wait_for_function("data.objects.report.length===0");assert page.locator('#importexcel').is_enabled();page.evaluate("select('root')");assert page.locator('#importexcel').is_disabled();page.evaluate("tree.objects.report=[{id:42,well_id:1,report_number:'1',report_date:'2024-02-10'}];load()")
    page.wait_for_function("nodes.has('report:42:pdf')")
    page.evaluate("select('report:42:pdf')");page.locator('.report-pdf-frame').wait_for();labels=page.locator('.tree-row .node-label').all_text_contents();assert labels.index('Лабораторный отчёт PDF')<labels.index('Исходные документы');assert not errors,errors
    browser.close()
print('PASS: clean upload history, diagnostics, journal labels/scroll, common import gate, PDF order (mocked API)')
