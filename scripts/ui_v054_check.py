"""Chromium smoke test for grouped history; uses synthetic API fixtures only."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os,re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.5.4')
mock=r'''
const base={kind:'excel',template:'report_modern',uploaded_at:'2026-12-11T18:30:00Z',confirmed:true,report_id:42,errors:0,warnings:0,integrity_ok:true,passport_mismatch:{},state:'ok'};
const files=[{...base,job_id:81,name:'report.xlsx',purpose:'report',state:'reviewed',passport_mismatch:{'Скважина':{source:'701',target:'1'}}},{...base,job_id:82,name:'hydration.xlsx',purpose:'hydration'},{...base,kind:'pdf',name:'report.pdf',uploaded_at:'2026-12-11T18:31:00Z'}];
const journal={...base,job_id:83,report_id:null,confirmed:false,template:'journal',purpose:'journal',name:'journal.xlsx',records:6};
const error={...base,job_id:84,report_id:null,confirmed:false,name:'invalid.xlsx',state:'error',errors:1};
const hist={file_count:5,journal_records:6,groups:[{kind:'report',report_id:42,report_number:'1',report_date:'2024-07-23',organization:'ДО',field:'Месторождение',well:'1',pad:'1',uploaded_at:files[2].uploaded_at,first_uploaded_at:files[0].uploaded_at,errors:0,warnings:1,attention:0,files},{kind:'journal',report_id:null,uploaded_at:journal.uploaded_at,errors:0,warnings:0,attention:0,files:[journal]},{kind:'unassigned',uploaded_at:error.uploaded_at,errors:1,warnings:0,attention:1,files:[error]}]};
const tree={objects:{organization:[{id:1,name:'ДО'}],field:[{id:1,organization_id:1,name:'Месторождение'}],well:[{id:1,field_id:1,number:'1',pad:'1'}],operation:[],report:[{id:42,well_id:1,report_number:'1',report_date:'2024-07-23'}]},counts:{}};
window.fetch=async(url)=>{const path=url.split('?')[0];let result={rows:[],total:0};if(path==='/api/tree')result=tree;else if(path==='/api/upload-history')result=hist;else if(path==='/api/imports/84')result={total:1,rows:[{severity:'error',sheet:'Лист1',cell:'A2',message:'Некорректное значение'}]};else if(path==='/api/test-journals/83/rows')result={total:6,rows:Array.from({length:6},(_,i)=>({values:{test_number:String(i+1),well:'701',test_date:'2024-07-23',series:'Тест '+(i+1),'времядо100сп(мин)':30+i}}))};else if(path==='/api/reports/42/pdf')result={attached:true,name:'report.pdf',byte_size:123};return {ok:true,json:async()=>JSON.parse(JSON.stringify(result))};};
'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820});page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content=mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for()
    page.evaluate("select('imports')");page.locator('.history-group').first.wait_for();assert page.locator('.history-group').count()==3
    group=page.locator('.history-group').first;assert not group.evaluate('(e)=>e.open');group.locator('summary.history-summary').click();assert group.locator('.history-file').count()==3
    assert group.get_by_text('report.pdf',exact=True).is_visible();assert group.get_by_role('link',name='Скачать PDF').get_attribute('href')=='/api/reports/42/pdf/view?download=true'
    assert '23.07.2024' in group.inner_text() and '11.12.2026' in group.inner_text();assert 'STAGING' not in page.locator('#content').inner_text()
    if os.getenv('GRP_HISTORY_PREVIEW'):page.screenshot(path=os.environ['GRP_HISTORY_PREVIEW'])
    page.evaluate("select('errors')");page.locator('.history-group').first.wait_for();g=page.locator('.history-group').first;g.locator('summary.history-summary').click();g.locator('.history-file-issues summary').first.click();g.get_by_text('Расхождения реквизитов — обработаны').wait_for();assert '701' in g.inner_text()
    g=page.locator('.history-group').last;g.locator('summary.history-summary').click();g.locator('.history-file-issues summary').click();g.get_by_text('Некорректное значение').wait_for();assert 'A2' in g.inner_text()
    page.evaluate("select('journal')");page.get_by_text('Распознано записей в проверенных журналах').wait_for();page.get_by_text('Время до 100 сП, мин',exact=True).wait_for();assert page.locator('#content tbody tr').count()==0 or page.get_by_text('Тест 6',exact=True).is_visible();assert page.get_by_text('Тест 6',exact=True).is_visible();assert 'STAGING' not in page.locator('#content').inner_text()
    page.evaluate("select('report:42:pdf')");page.locator('.report-pdf-frame').wait_for();labels=page.locator('.tree-row .node-label').all_text_contents();assert labels.index('Лабораторный отчёт PDF')<labels.index('Исходные документы');assert not errors,errors
    browser.close()
print('PASS: collapsed report groups, Excel/PDF, per-file issues, journal rows, dates and tree order (mocked API)')
