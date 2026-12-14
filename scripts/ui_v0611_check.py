"""Chromium smoke test using an in-memory mock of the well description API."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json,os,re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.11')
fixture={'objects':{'organization':[{'id':1,'name':'Demo'}],'field':[{'id':2,'organization_id':1,'name':'Demo field'}],'well':[{'id':3,'field_id':2,'number':'001','pad':'01','description':'Старое описание','operations_description':'Старые операции','description_rows':[]},{'id':4,'field_id':2,'number':'002','pad':'01','description_rows':[]}],'report':[],'operation':[]},'counts':{}}
mock=r'''
window.calls=[];window.rejectSave=false;window.fetch=async (url,opts={})=>{let result={rows:[],total:0},status=200;
if(url==='/api/tree')result=structuredClone(fixture);
else if(url==='/api/wells/3/description'&&opts.method==='PUT'){const b=JSON.parse(opts.body);calls.push(b);if(window.rejectSave){status=422;result={detail:'Тестовая ошибка'};}else{const w=fixture.objects.well[0];Object.assign(w,{description:b.description,operations_description:null,description_rows:b.rows});result={ok:true,description:w.description,operations_description:null,description_rows:w.description_rows};}}
return {ok:status===200,status,json:async()=>result};};
'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820});page.set_default_timeout(7000)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content='const fixture='+json.dumps(fixture)+';'+mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for()
    for id_ in ('organization:1','field:2','well:3'):
        page.evaluate('(id)=>select(id)',id_);assert page.locator('#content .properties').count()==0
        assert page.get_by_role('button',name='Изменить название в дереве').is_visible() and page.get_by_role('button',name='Удалить объект').is_visible()
    page.evaluate("select('well:3:info')");panel=page.locator('.well-description');assert panel.count()==1 and page.locator('#content .properties').count()==0
    assert panel.get_by_text('Старое описание',exact=False).is_visible() and panel.get_by_text('Старые операции',exact=False).is_visible();assert panel.locator('textarea').count()==0
    panel.get_by_role('button',name='Редактировать описание').click();txt=panel.get_by_label('Текст описания');assert 'Старые операции' in txt.input_value();txt.fill(txt.input_value()+'\nНовая запись')
    panel.get_by_role('button',name='Таблица',exact=True).click();panel.get_by_label('Параметр 1',exact=True).fill('Глубина');panel.get_by_label('Значение 1',exact=True).fill('2500');panel.get_by_label('Ед. изм. 1',exact=True).fill('м');panel.get_by_role('button',name='+ Добавить строку').click();panel.get_by_label('Параметр 2',exact=True).fill('Лишняя');panel.get_by_role('button',name='Удалить строку 2').click();panel.get_by_role('button',name='Текст',exact=True).click();assert 'Новая запись' in txt.input_value()
    page.evaluate('window.rejectSave=true');panel.get_by_role('button',name='Сохранить',exact=True).click();panel.get_by_text('Тестовая ошибка',exact=True).wait_for();assert 'Новая запись' in txt.input_value();page.evaluate('window.rejectSave=false');panel.get_by_role('button',name='Сохранить',exact=True).click();panel.get_by_text('2500',exact=True).wait_for();assert panel.locator('textarea').count()==0
    assert page.evaluate('calls[1].rows')==[{'parameter':'Глубина','value':'2500','unit':'м'}];assert 'Старые операции' in page.evaluate('calls[1].previous_description')
    page.evaluate('load()');panel.get_by_text('2500',exact=True).wait_for();assert panel.get_by_text('Новая запись',exact=False).is_visible()
    panel.get_by_role('button',name='Редактировать описание').click();panel.get_by_label('Текст описания').fill('Отменённое');panel.get_by_role('button',name='Отмена',exact=True).click();assert panel.get_by_text('Новая запись',exact=False).is_visible();assert len(page.evaluate('calls'))==2
    page.evaluate("select('well:4:info')");assert panel.get_by_text('Описание не добавлено.',exact=True).is_visible();page.evaluate("select('well:3:info')")
    if os.environ.get('GRP_DESCRIPTION_PREVIEW'):page.screenshot(path=os.environ['GRP_DESCRIPTION_PREVIEW'])
    assert not errors,errors;browser.close()
print('PASS: hierarchy without properties, actions preserved, single description, legacy notes, text/table, row removal, error, save, reload, cancel, well isolation')
