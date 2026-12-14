"""Chromium smoke test: unified creation using a mock API (no PostgreSQL writes)."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os,re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.13')
mock=r'''
window.fixture={objects:{organization:[],field:[],well:[],operation:[],report:[]},counts:{}};window.calls=[];window.failNext=false;
const o=fixture.objects;
function make(k,attrs){const row={id:o[k].length+1,...attrs};o[k].push(row);return row;}
function report(w,v){return make('report',{well_id:w,report_number:v.report_number,report_date:v.report_date,formation_temp_c:v.formation_temp_c,revision_no:1,sections:{}});}
window.fetch=async (url,opts={})=>{let result={rows:[],documents:[],total:0};if(url==='/api/tree')result=fixture;else if(opts.method==='POST'){
const v=JSON.parse(opts.body);calls.push([url,v]);if(failNext){failNext=false;return {ok:false,status:409,json:async()=>({detail:'Объект уже существует.'})};}
if(url==='/api/reports/create'){const org=make('organization',{name:v.organization}),field=make('field',{organization_id:org.id,name:v.field}),well=make('well',{field_id:field.id,number:v.well,pad:v.pad});result={objects:{report:report(well.id,v)}};}
else if(url==='/api/reports/for-well')result=report(v.well_id,v);
else if(url==='/api/objects'){const k=v.kind,attrs={organization:{name:v.name},field:{name:v.name,organization_id:v.parent_id},well:{number:v.name,field_id:v.parent_id,pad:v.pad},operation:{operation_key:v.name,well_id:v.parent_id,operation_date:v.object_date}}[k];result=make(k,attrs);}}
return {ok:true,status:200,json:async()=>JSON.parse(JSON.stringify(result))};};
'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820},locale='ru-RU');page.set_default_timeout(7000)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content=mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for();loc=page.locator
    def fill(**kwargs):
        for k,v in kwargs.items():loc('#'+k).fill(v)
    def save(target):
        loc('#hsave').click();loc('#hierarchymodal').wait_for(state='hidden');page.wait_for_function('selected==='+repr(target))
    def menu(label,action):
        loc('#tree .node-label').get_by_text(label,exact=True).click(button='right');page.get_by_role('button',name=action,exact=True).click()
    loc('#create').click();assert loc('#kind').input_value()=='report' and loc('#newpath').is_visible();assert loc('#parent').input_value()=='__new__';assert loc('#hreportdate').input_value()==page.evaluate('todayLocal()');assert loc('#htemp').get_attribute('placeholder')=='89';assert not loc('#hierarchyform').evaluate('f=>f.checkValidity()')
    fill(horg='Учебное общество',hfield='Месторождение A',hwell='001A',hpad='15',hreport='DEMO-01',hreportdate='2024-02-10');save('report:1');assert page.evaluate('calls[0][1].formation_temp_c')==89
    loc('#create').click();assert loc('#kind').input_value()=='report' and loc('#parent').input_value()=='1' and loc('#newpath').is_hidden();assert loc('#hreport').input_value()=='';fill(hreport='91/2024',hreportdate='2024-02-11');save('report:2');assert page.evaluate('calls[1][1].well_id')==1
    # Right click is independent of the current selection and fixes the correct parent.
    loc('#expand').click();menu('Учебное общество','Добавить месторождение');assert loc('#kind').input_value()=='field' and loc('#parent').input_value()=='1';assert loc('#kind').is_disabled() and loc('#parent').is_disabled();fill(name='Месторождение B');save('field:2')
    menu('Месторождение B','Добавить скважину');assert loc('#pad').is_visible() and not loc('#pad').get_attribute('required');fill(name='002');save('well:2')
    menu('Скважина 002','Добавить лабораторный отчёт');assert loc('#kind').input_value()=='report' and loc('#parent').input_value()=='2' and loc('#newpath').is_hidden();fill(hreport='92/2024');save('report:3');assert page.evaluate('calls.at(-1)[1].well_id')==2
    page.evaluate("select('root')");menu('База данных ГРП','Добавить дочернее общество');assert loc('#parentlabel').is_hidden() and loc('#reportfields').is_hidden();fill(name='Второе общество');save('organization:2')
    loc('#create').click();assert loc('#kind').input_value()=='field' and loc('#parent').input_value()=='2';loc('#kind').select_option('report');assert loc('#parent').input_value()=='__new__';assert loc('#newpath').is_visible();loc('#hcancel').click()
    # Toolbar selection supports standalone types; hidden inputs never block submission.
    page.evaluate("select('well:2')");loc('#create').click();loc('#kind').select_option('operation');assert loc('#date').is_visible() and loc('#padlabel').is_hidden() and loc('#reportfields').is_hidden();fill(name='ОП-1',date='2024-07-25');save('well:2:info')
    loc('#create').click();assert loc('#kind').input_value()=='report';fill(hreport='93/2024');page.evaluate('failNext=true');loc('#hsave').click();loc('#hformerror').get_by_text('Объект уже существует.').wait_for();assert loc('#hierarchymodal').is_visible() and loc('#hreport').input_value()=='93/2024';loc('#hcancel').click()
    # Parent is filtered by level, not by a guessed name. New path is also available on populated DB.
    loc('#create').click();loc('#parent').select_option('__new__');assert loc('#hwell').input_value()=='' and loc('#hfield').input_value()=='Месторождение B';loc('#hcancel').click()
    page.evaluate("select('well:1:lab')");page.get_by_role('button',name='Создать лабораторный отчёт',exact=True).click();assert loc('#parent').input_value()=='1' and loc('#parent').is_disabled();loc('#hcancel').click()
    page.evaluate("select('root')");loc('#create').click();loc('#parent').select_option('__new__');page.set_viewport_size({'width':800,'height':600});assert loc('#hsave').is_visible() and loc('#hclose').is_visible();assert loc('#hsave').bounding_box()['y']+loc('#hsave').bounding_box()['height']<=600
    if os.getenv('GRP_CREATE_PREVIEW'):
        page.set_viewport_size({'width':1450,'height':820});loc('#toast').evaluate('e=>e.hidden=true');page.screenshot(path=os.environ['GRP_CREATE_PREVIEW'])
    loc('#hcancel').click();assert not errors,errors;browser.close()
print('PASS: full path, existing well, root/org/field/well context, optional pad, separate operation, cancel, validation, error, compact dialog')
