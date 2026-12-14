"""Chromium smoke test: mocked API, synthetic errors, no production data."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, os, re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.10')
fixture={'objects':{'organization':[{'id':1,'name':'Demo'}],'field':[{'id':1,'organization_id':1,'name':'Demo field'}],'well':[{'id':1,'field_id':1,'number':'001','pad':'01'}],'report':[{'id':42,'well_id':1,'report_number':'DEMO-1','report_date':'2026-01-01','sections':{}}],'operation':[]},'counts':{'journal':6}}
mock=r'''
window.calls=[];window.fetch=async (url,opts={})=>{const path=url.split('?')[0];let result={rows:[],total:0};let status=200;
if(path==='/api/tree')result=fixture;
else if(path==='/api/imports'&&opts.method==='POST'){let f=opts.body.get('file').name;calls.push(f);const id={'hydration.xlsx':1,'temperature.xlsx':2,'sst.xlsx':3}[f];if(!id)throw Error('wrong route');result={duplicate:false,job_id:id,template:id===3?'normalized_measurements':'lab_series',status:id===2?'rejected':'validated',errors:id===2?51:0,warnings:id===3?1:0};}
else if(path==='/api/import-pdf-check'){status=422;result={detail:'Файл не является PDF.'};}
else if(path.endsWith('/check-assignment'))result={ok:true};
else if(path.endsWith('/assignment')){const id=Number(path.split('/')[3]);result={id,template:id===3?'normalized_measurements':'lab_series',status:id===2?'rejected':'validated',suggested:id===1?'hydration':id===2?'temperature':'sst'};}
else if(path==='/api/imports/2'){const offset=Number(new URLSearchParams(url.split('?')[1]).get('offset'));result={total:51,rows:Array.from({length:offset===0?50:1},(_,i)=>({severity:'error',code:'invalid_value',sheet:'Вязкость от температуры',row:offset+i+2,cell:'C'+(offset+i+2),message:'Ожидается число.',original:{value:'abc'},expected:'number'}))};}
else if(path==='/api/imports/3')result={total:1,rows:[{severity:'warning',code:'row_gap',sheet:'Измерения',row:4,message:'Пропуск строки.'}]};
return {ok:status===200,status,json:async()=>result};};
'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820});page.set_default_timeout(7000)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content='const fixture='+json.dumps(fixture)+';'+mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for();assert page.locator('#content .metric').count()==4;assert 'Записи журналов' not in page.locator('#content').inner_text();assert 'Проверка формата' not in page.locator('#content').inner_text()
    page.locator('#importexcel').click();page.locator('#ifiles').set_input_files([{'name':n,'mimeType':'application/octet-stream','buffer':b'test'} for n in ('hydration.xlsx','temperature.xlsx','sst.xlsx','report.pdf','other.txt')]);page.locator('#istart').click();page.get_by_text('Проверьте сообщения у файлов.',exact=False).wait_for()
    rows=page.locator('#iqueue .upload-row');assert rows.count()==5;assert rows.nth(0).locator('.upload-complete').inner_text().startswith('✓');assert rows.nth(0).get_by_text('Подробнее',exact=True).count()==0;assert rows.nth(1).locator('.upload-problem').inner_text().startswith('✕');assert rows.nth(2).locator('.upload-warning').inner_text().startswith('!');assert rows.nth(3).locator('.upload-problem').count()==1;assert rows.nth(4).locator('.upload-problem').count()==1
    rows.nth(1).get_by_role('button',name='Подробнее').click();d=page.locator('#importissuesmodal');d.get_by_text('Ячейка C2',exact=False).first.wait_for();assert d.get_by_text('Ожидается число.',exact=True).count()==50
    d.get_by_role('button',name='Показать подробный журнал').click();assert d.get_by_text('abc',exact=True).count()==50;assert d.get_by_text('Число',exact=True).count()==50
    if os.environ.get('GRP_ISSUES_PREVIEW'):page.screenshot(path=os.environ['GRP_ISSUES_PREVIEW'])
    d.get_by_role('button',name='Далее').click();d.get_by_text('Ячейка C52',exact=False).wait_for();assert d.get_by_text('abc',exact=True).count()==1
    page.keyboard.press('Escape');assert not d.is_visible();assert page.locator('#importmodal').is_visible();assert rows.count()==5 and page.locator('#importreport').input_value()=='42'
    rows.nth(2).get_by_role('button',name='Подробнее').click();d.get_by_text('Строка 4',exact=False).wait_for();assert d.get_by_text('Ячейка',exact=False).count()==0;page.locator('#importissuesclose').click()
    rows.nth(3).get_by_role('button',name='Подробнее').click();d.get_by_text('Файл не является PDF.',exact=True).wait_for();page.locator('#importissuesclose').click();rows.nth(4).get_by_role('button',name='Подробнее').click();d.get_by_text('Неверный формат файла',exact=True).wait_for();page.locator('#importissuesclose').click()
    assert len(page.evaluate('calls'))==3;assert not errors,errors;browser.close()
print('PASS: four home counters, mixed imports, success/warning/error, exact cell, technical log, pagination, nested modal, unsupported file, PDF error, queue preserved')
