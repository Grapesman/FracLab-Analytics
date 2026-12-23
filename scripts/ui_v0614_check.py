"""Chromium smoke test using local project HTML and simulated API. No production writes."""
from playwright.sync_api import sync_playwright
import os, re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
fixture={k:[] for k in ('organization','field','well','report','operation')}; calls=[]; errors=[]; fail=[False]

def route(url,payload):
    url=url.split('/api/')[-1];result={'rows':[],'documents':[],'total':0};status=200
    if url=='tree':result={'objects':fixture,'counts':{}}
    elif url=='objects/chain':
        calls.append(payload)
        if fail[0]:
            fail[0]=False;return {'status':422,'body':{'detail':'Проверьте данные.'}}
        result={'objects':{}};parent=None
        for k in ('organization','field','well','report'):
            if k not in payload:break
            v=payload[k]
            if 'id' in v:
                row=next(x for x in fixture[k] if x['id']==v['id'])
                if parent is not None:assert row[{'field':'organization_id','well':'field_id','report':'well_id'}[k]]==parent
            else:
                row={'id':len(fixture[k])+1,**v}
                if k=='well':row['number']=row.pop('name')
                if parent is not None:row[{'field':'organization_id','well':'field_id','report':'well_id'}[k]]=parent
                if k=='report':row['sections']={}
                fixture[k].append(row)
            parent=row['id'];result['objects'][k]={'id':parent,'status':'reused' if 'id' in v else 'created'}
        status=201
    return {'status':status,'body':result}

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':900},locale='ru-RU');page.set_default_timeout(7000)
    page.on('pageerror',lambda e:errors.append(str(e)));page.expose_function('mockRequest',route)
    html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.14')
    page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content="window.fetch=async (url,opts={})=>{const r=await mockRequest(url,opts.body?JSON.parse(opts.body):null);return {ok:r.status<400,status:r.status,json:async()=>r.body};}")
    for name in ('workflow.js','app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for();loc=page.locator
    def fill(k,v):loc('#'+k).fill(v)
    def save(target):
        loc('#hsave').click();loc('#hierarchymodal').wait_for(state='hidden');page.wait_for_function('selected==='+repr(target))
    def menu(label,action):
        loc('#tree .node-label').get_by_text(label,exact=True).click(button='right');page.get_by_role('button',name=action,exact=True).click()
    def plus():loc('#chainadd').click()
    loc('#create').click();assert loc('#kind').input_value()=='organization';assert loc('#chainadd').is_disabled();assert loc('#hsave').is_disabled();assert loc('#kind option').all_text_contents()==['Дочернее общество','Месторождение','Скважина','Лабораторные исследования'];fill('chain-name-organization','Учебное общество');plus();fill('chain-name-field','Месторождение A');plus();fill('chain-name-well','007');fill('chain-pad','15');plus();assert loc('#hreportdate').input_value()==page.evaluate('todayLocal()');assert loc('#htemp').get_attribute('placeholder')=='89';fill('hreport','DEMO-01');assert not calls
    if os.getenv('GRP_CREATE_PREVIEW'):
        page.set_viewport_size({'width':1450,'height':1150});loc('.create-body').evaluate('e=>e.scrollTop=0');page.screenshot(path=os.environ['GRP_CREATE_PREVIEW']);page.set_viewport_size({'width':1450,'height':900})
    save('report:1');assert len(calls)==1 and calls[0]['well']=={'name':'007','pad':'15'} and calls[0]['report']['formation_temp_c']==89
    loc('#create').click();assert loc('#kind').input_value()=='report';assert loc('#chain-well').input_value()=='1';fill('hreport','DEMO-02');save('report:2');assert calls[-1]['organization']=={'id':1} and calls[-1]['well']=={'id':1}
    loc('#expand').click();menu('Учебное общество','Добавить месторождение');assert loc('#chain-organization').is_disabled();fill('chain-name-field','Месторождение B');save('field:2');assert calls[-1]=={'organization':{'id':1},'field':{'name':'Месторождение B'}}
    menu('Месторождение B','Добавить скважину');assert loc('#chain-field').is_disabled();assert loc('#chain-well option').count()==1;fill('chain-name-well','008');save('well:2');assert calls[-1]['well']['pad'] is None
    page.evaluate("select('root')");loc('#create').click();fill('chain-name-organization','Общество B');save('organization:2');assert calls[-1]=={'organization':{'name':'Общество B'}}
    page.evaluate("select('root')");loc('#create').click();loc('#chain-organization').select_option('1');
    if os.getenv('GRP_CREATE_STEP_PREVIEW'):page.screenshot(path=os.environ['GRP_CREATE_STEP_PREVIEW'])
    plus();assert loc('#chain-field option').count()==3;loc('#chain-field').select_option('1');plus();assert loc('#chain-well option').count()==2;loc('#chain-well').select_option('1');plus();fill('hreport','DEMO-03');fail[0]=True;loc('#hsave').click();loc('#hformerror').get_by_text('Проверьте данные.').wait_for();assert loc('#hreport').input_value()=='DEMO-03';loc('#hcancel').click()
    page.evaluate("select('root')");loc('#create').click();loc('#kind').select_option('report');loc('#chain-organization').select_option('2');assert loc('#chain-field option').count()==1;assert loc('#chain-well option').count()==1;assert loc('#hsave').is_disabled();page.set_viewport_size({'width':800,'height':600});assert loc('#hsave').bounding_box()['y']+loc('#hsave').bounding_box()['height']<=600;loc('#hcancel').click();assert not errors,errors;browser.close()
print('PASS: progressive form, one request, existing parents, scoped choices, context menu, cancellation, error and responsive layout')
