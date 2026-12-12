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
window.fetch=async(url,opts={})=>{let result={rows:[],total:0};if(url==='/api/tree')result=tree;else if(url.endsWith('/display-name')){const k=url.split('/')[3],id=Number(url.split('/')[4]);const row=tree.objects[k].find(r=>r.id===id);row.display_name=JSON.parse(opts.body).value||null;renames++;result={ok:true};}else if(url.endsWith('/empty-branch')){result=url.includes('/organization/2/')?{allowed:false,blockers:[{label:'Лабораторные отчёты',count:1}]}:plan;}else if(url.endsWith('/delete-empty-branch')){if(JSON.parse(opts.body).token!==plan.token)throw Error('wrong token');deletes++;for(const k of ['organization','field','well'])tree.objects[k]=tree.objects[k].filter(r=>r.id!==1);result={ok:true,deleted:3};}return {ok:true,json:async()=>JSON.parse(JSON.stringify(result))};};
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
    page.get_by_role('button',name='Удалить объект').click();page.get_by_text('Удаление невозможно: Лабораторные отчёты — 1.',exact=True).wait_for();assert page.evaluate('deletes')==0
    page.evaluate("select('organization:1')")
    def cancel(d):
        assert 'Old field' in d.message and '3 объектов' in d.message;d.dismiss()
    page.once('dialog',cancel);page.get_by_role('button',name='Удалить объект').click();assert page.evaluate('deletes')==0
    page.once('dialog',lambda d:d.accept('УДАЛИТЬ'));page.get_by_role('button',name='Удалить объект').click();page.wait_for_function("!nodes.has('organization:1')")
    assert page.evaluate('deletes')==1 and page.evaluate("nodes.has('report:42')")
    page.evaluate("select('organization:2')");page.once('dialog',lambda d:d.accept(''));page.get_by_role('button',name='Изменить название в дереве').click();page.wait_for_function("nodes.get('organization:2').label==='Official org'")
    assert page.evaluate('renames')==2 and not errors,errors
    browser.close()
print('PASS: custom label, canonical search, guarded branch preview/cancel/delete, active branch protection (mocked API)')
