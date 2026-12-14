"""Check connection dialog and clipboard in Chromium, with synthetic API and clipboard responses."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, os, re

root = Path(__file__).resolve().parents[1]
params = {'host':'127.0.0.1','port':5433,'database':'grp','username':'grp_viewer','jdbc':'jdbc:postgresql://127.0.0.1:5433/grp'}
labels = ['Хост','Порт','База','Пользователь','JDBC']
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'), headless=True, args=['--no-sandbox'])
    context = browser.new_context(viewport={'width':1450,'height':820})
    page = context.new_page()
    errors = []
    page.on('pageerror',lambda e: errors.append(str(e)))
    html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.4')
    page.set_content(html)
    page.add_style_tag(content=(root/'app/static/style.css').read_text())
    page.add_script_tag(content="const connectionParams="+json.dumps(params)+"; let copiedValue=''; Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async(v)=>{copiedValue=v;},readText:async()=>copiedValue}}); window.fetch=async(url)=>({ok:true,json:async()=>url==='/api/connection'?connectionParams:{objects:{organization:[],field:[],well:[],operation:[],report:[]},counts:{},status:'ok'}});")
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.locator('#dbconnect').click()
    d=page.locator('#dbmodal');d.wait_for()
    assert d.locator('.db-copy').count()==5
    assert 'VIEWER_PASSWORD' not in d.inner_text() and '.env' not in d.inner_text() and 'run.py' not in d.inner_text()
    for label,value in zip(labels,params.values()):
        d.get_by_role('button',name='Копировать: '+label,exact=True).click()
        page.get_by_role('status').filter(has_text=label+': скопировано.').wait_for()
        assert page.evaluate('navigator.clipboard.readText()')==str(value)
        toast=page.locator('#toast');assert toast.evaluate('(e)=>e.closest("dialog").id')=='dbmodal'
        b=toast.bounding_box();assert b['x']>900 and b['y']>650
    if os.environ.get('PREVIEW_PATH'):
        page.screenshot(path=os.environ['PREVIEW_PATH'])
    page.evaluate("Object.defineProperty(navigator.clipboard,'writeText',{configurable:true,value:()=>Promise.reject(new Error('denied'))})")
    d.get_by_role('button',name='Копировать: Хост',exact=True).click()
    page.get_by_text('Не удалось скопировать. Выделите значение и скопируйте вручную.',exact=True).wait_for()
    d.get_by_role('button',name='Закрыть',exact=True).click();d.wait_for(state='hidden')
    page.wait_for_function("document.getElementById('toast').parentElement===document.body")
    page.locator('#dbconnect').click();d.wait_for();assert d.locator('.db-copy').count()==5
    page.keyboard.press('Escape');d.wait_for(state='hidden')
    page.set_viewport_size({'width':375,'height':700});page.locator('#dbconnect').click();d.wait_for()
    assert d.evaluate('(e)=>e.scrollWidth<=e.clientWidth')
    assert not errors,errors
    browser.close()
print('PASS: 5 clipboard values, visible notifications, clipboard rejection, close/reopen, Escape, narrow window (mocked API and clipboard)')
