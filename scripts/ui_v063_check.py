"""Exercise display labels and guarded cleanup with synthetic API responses in Chromium."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os,re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.3')
mock=r'''
const tree={objects:{organization:[{id:1,name:'Old org'},{id:2,name:'Official org'}],field:[{id:1,organization_id:1,name:'Old field'},{id:2,organization_id:2,name:'Official field'}],well:[{id:1,field_id:1,number:'1',pad:'1'},{id:2,field_id:2,number:'200',pad:'2'}],operation:[],report:[{id:42,well_id:2,report_number:'R-1',report_date:'2024-01-01'}]},counts:{}};
const plan={allowed:true,objects:[{kind:'organization',id:1,name:'Old org'},{kind:'field',id:1,name:'Old field'},{kind:'well',id:1,name:'1 · куст 1'}],blockers:[],token:'a'.repeat(64)};
let deletes=0,renames=0;
window.fetch=async(url,opts={})=>{let result={rows:[],total:0};if(url==='/api/tree')result=tree;else if(url.endsWith('/display-name')){const k=url.split('/')[3],id=Number(url.split('/')[4]);const row=tree.objects[k].find(r=>r.id===id);row.display_name=JSON.parse(opts.body).value||null;renames++;result={ok:true};}else if(url.startsWith('/api/maintenance/delete-plan/')){const id=Number(url.split('/').pop());if(!opts.body){result={name:id===1?'Old org':'Official org',groups:[{label:'Дочерние общества',count:1},{label:'Месторождения',count:1},{label:'Скважины',count:1},...(id===2?[{label:'Лабораторные отчёты',count:1}]:[])],token:plan.token};}else{if(JSON.parse(opts.body).token!==plan.token)throw Error('wrong token');deletes++;for(const k of ['organization','field','well'])tree.objects[k]=tree.objects[k].filter(r=>r.id!==id);if(id===2)tree.objects.report=[];result={ok:true};}}return {ok:true,json:async()=>JSON.parse(JSON.stringify(result))};};
'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820});page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content=mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for()
    page.evaluate("select('organization:2')")
    page.once('dialog',lambda d:d.accept('Моя подпись'))
    page.get_by_role('button',name='Изменить название в дереве').click()
    page.wait_for_function("nodes.get('organization:2').label==='Моя подпись'")
    assert page.evaluate("data.objects.organization[1].name")== 'Official org'
    assert 'Official org' in page.locator('#content').inner_text()
    page.locator('#search').fill('Official org');assert page.get_by_role('treeitem').filter(has_text='Моя подпись').is_visible();page.locator('#search').fill('')
    page.get_by_role('button',name='Удалить объект').click();page.locator('#deletemodal').wait_for();assert not page.locator('#deletegroups').is_visible() and 'все связанные' in page.locator('#deletedescription').inner_text();page.locator('#deletecancel').click();assert page.evaluate('deletes')==0
    page.evaluate("select('organization:1')")
    page.get_by_role('button',name='Удалить объект').click();page.locator('#deletemodal').wait_for();assert 'Old org' in page.locator('#deletedescription').inner_text();page.locator('#deletecancel').click();assert page.evaluate('deletes')==0
    page.get_by_role('button',name='Удалить объект').click();page.locator('#deletemodal').wait_for();page.locator('#deletedo').click();page.wait_for_function("!nodes.has('organization:1')")
    assert page.evaluate('deletes')==1 and page.evaluate("nodes.has('report:42')")
    page.evaluate("select('organization:2')");page.once('dialog',lambda d:d.accept(''));page.get_by_role('button',name='Изменить название в дереве').click();page.wait_for_function("nodes.get('organization:2').label==='Official org'")
    page.get_by_role('button',name='Удалить объект').click();page.locator('#deletemodal').wait_for();page.locator('#deletedo').click();page.wait_for_function("!nodes.has('report:42')");assert page.evaluate('deletes')==2
    assert page.evaluate('renames')==2 and not errors,errors
    browser.close()
print('PASS: custom label, canonical search, branch preview/cancel/delete, active branch deletion (mocked API)')
