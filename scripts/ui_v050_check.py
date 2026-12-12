"""Chromium smoke test using mocked APIs; persisted decisions modeled server-side."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os,re
root=Path(__file__).resolve().parents[1]
html=re.sub(r'<(?:link|script)[^>]*?(?:/static/)[^>]*>(?:</script>)?', '', (root/'app/templates/index.html').read_text()).replace('{{version}}','0.6.1')
mock=r'''
const kinds50=['water','recipes','chem','hydration','temperature','sst','stability','rcp','experiments','documents'];
window.fixture50={objects:{organization:[{id:1,name:'ДО'}],field:[{id:1,organization_id:1,name:'Месторождение'}],well:[{id:1,field_id:1,number:'1',pad:'1'}],operation:[],report:[{id:42,well_id:1,report_number:'1',report_date:'2026-12-11',sections:Object.fromEntries([...kinds50,'pdf'].map(k=>[k,{state:['water','recipes','chem','documents','sst'].includes(k)?'warning':'available',count:1}]))},{id:43,well_id:1,report_number:'2',report_date:'2026-12-11',sections:{water:{state:'empty',count:0}}}]},counts:{}};
window.chosen60=null;window.docs52=false;window.done52=false;window.decisions50={};window.calls50=[];window.reject50=false;
const mm50={'ДО':{source:'Общество B',target:'ДО'},'Месторождение':{source:'Поле B',target:'Месторождение'}};
const recipe50={recipe_block:'Линейный гель',name:'DEMO-G',role:'Загуститель',value:{min:4,max:4},unit:'кг/м3',lot:'DEMO-LOT'};
const measured50={series:'DEMO-G 3,0 кг/м³ + DEMO-CI 1,0 л/м³',elapsed_min:1,sample_temp_c:89,viscosity_mpas:40,shear_rate_s_inv:100};
function doc50(cat,id=81){const mismatch=['water','recipes','chem','documents'].includes(cat)&&id===81?mm50:{};const blocked=cat==='sst';return {job_id:id,original_name:id===81?'report.xlsx':'second.xlsx',purpose:'report',status:blocked?'rejected':'validated',integrity_ok:true,section_rows:1,passport_mismatch:mismatch,warning_review:{revision:'rev'+id,warning_count:id===82?1:0,error_count:blocked?1:0,blocked,can_review:!blocked&&(Object.keys(mismatch).length>0||id===82),passport_choice:Object.keys(mismatch).length&&chosen60?{source:chosen60}:null,decision:Object.keys(mismatch).length?'approved':decisions50[cat+':'+id]||null}};}
window.fetch=async (url,opts={})=>{const path=url.split('?')[0];const q=new URLSearchParams(url.split('?')[1]);let result,ok=true;
 if(path==='/api/tree')result=fixture50;
 else if(path.includes('/category/'))result={rows:[]};
 else if(path.includes('/preview/')){const cat=path.split('/').pop(),id=Number(q.get('job_id')||81);let rows=[];if(cat==='water')rows=[{sheet:'Состав воды',target:'water',status:'review',values:{name:'Сульфат',value:50,unit:'мг/л',comparator:'<'}}];else if(['recipes','chem'].includes(cat))rows=[{sheet:'Рецептуры',target:'recipe',values:recipe50}];else if(cat==='hydration')rows=[{sheet:'Гидратация',target:'hydration_curve',values:{...measured50,lower_mpas:38,upper_mpas:42}}];else if(cat==='temperature')rows=[{sheet:'Вязкость от температуры',target:'temperature_curve',values:{series:'A',temp_c:20,viscosity_mpas:30}}];else if(cat!=='documents')rows=[{sheet:'Измерения',target:'normalized_measurement',values:measured50}];result=path.includes('/43/')?{documents:[],rows:[],total:0}:{documents:[doc50(cat),...(cat==='water'?[doc50(cat,82)]:[])],rows,total:cat==='documents'?1:rows.length};if(cat==='documents'&&docs52){const clean={...doc50(cat,83),original_name:'temperature.xlsx',purpose:'temperature',warning_review:{revision:'rev83',warning_count:0,error_count:0,blocked:false,can_review:false,decision:null}};const pending=doc50(cat,81);if(done52){pending.warning_review.resolved_by_sections=true;pending.warning_review.can_review=false;}result={documents:[clean,pending],rows:[],total:2};}}
 else if(path.includes('/passport-choice')){const b=JSON.parse(opts.body);calls50.push(b);if(reject50){ok=false;result={detail:'Тестовая ошибка'};}else{chosen60=b.source;for(const k of ['water','recipes','chem','documents'])fixture50.objects.report[0].sections[k].state='reviewed';result={ok:true,source:b.source};}}
 else if(path.includes('/warnings/')){let cat=path.split('/').pop(),b=JSON.parse(opts.body);calls50.push(b);if(reject50){ok=false;result={detail:'Тестовая ошибка'};}else{decisions50[cat+':'+b.job_id]=b.decision;fixture50.objects.report[0].sections[cat].state='reviewed';result={ok:true,decision:b.decision};}}
 else if(path==='/api/imports/82')result={rows:[{severity:'warning',sheet:'Анализ',cell:'A2',message:'Проверьте единицу'}],total:1};
 else if(path==='/api/imports/81')result={rows:[],total:0};
 else if(path==='/api/reports/42/pdf')result={attached:true,name:'report.pdf',size:1024};
 else result={rows:[],total:0};return {ok,json:async()=>JSON.parse(JSON.stringify(result))};};
'''
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1450,'height':820});page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept());page.set_content(html);page.add_style_tag(content=(root/'app/static/style.css').read_text());page.add_script_tag(content=mock)
    for name in ('app.js','charts.js','maintenance.js'):page.add_script_tag(content=(root/'app/static'/name).read_text())
    page.get_by_text('PostgreSQL подключён',exact=True).wait_for()
    # All node labels, including inactive available/reviewed/empty/warning, use regular weight.
    def assert_tree_weight():
        rows=page.locator('.tree-row .node-label').evaluate_all("es=>es.map(e=>({label:e.textContent,selected:e.parentElement.classList.contains('selected'),weight:getComputedStyle(e).fontWeight}))")
        assert sum(r['selected'] for r in rows)==1,rows
        assert all(r['weight']==('600' if r['selected'] else '400') for r in rows),rows
    assert_tree_weight()
    def choose(cat):
        page.evaluate(f"select('report:42:{cat}')");page.locator('.documents-table' if cat=='documents' else '.water-source').wait_for();assert_tree_weight()
    choose('water');assert page.locator('.water-table th').all_text_contents()==['Показатель','Значение','Ед. изм.'];assert page.locator('.water-table td').all_text_contents()==['Сульфат','< 50','мг/л']
    page.locator('.water-issues > summary').click();assert page.locator('.passport-choice-row > div').count()==3;assert page.locator('.pending-issues').count()==1;assert not page.locator('.reviewed-issues').count();assert not page.get_by_text('Выберите один вариант для всего отчёта.',exact=True).count();assert not page.locator('.water-review-note').count();assert not page.locator('.passport-choice-table .passport-choice-row').count()
    save=page.get_by_role('button',name='Утвердить и сохранить');assert save.is_disabled();page.get_by_role('checkbox',name='Данные Excel').check();assert save.is_enabled();page.get_by_role('checkbox',name='Данные отчёта').check();assert not page.get_by_role('checkbox',name='Данные Excel').is_checked();save.click();page.locator('.reviewed-issues').wait_for();assert page.evaluate('chosen60')=='manual'
    page.locator('.water-issues > summary').click();page.get_by_role('button',name='Изменить значение в базе данных').click();page.get_by_role('checkbox',name='Данные Excel').check();page.evaluate('reject50=true');page.get_by_role('button',name='Утвердить и сохранить').click();page.get_by_text('Тестовая ошибка',exact=True).wait_for();assert page.evaluate('chosen60')=='manual';page.evaluate('reject50=false');page.get_by_role('button',name='Утвердить и сохранить').click();page.wait_for_function("chosen60==='excel'");page.locator('.reviewed-issues').wait_for()
    choose('recipes');page.locator('.water-issues > summary').click();assert page.get_by_role('checkbox',name='Данные Excel').is_checked();assert page.get_by_role('checkbox',name='Данные Excel').is_disabled();assert '4' in page.locator('.clean-engineering-table').first.locator('td').all_text_contents()
    choose('water');page.locator('#water-source').select_option('82');page.locator('.pending-issues').wait_for();assert page.get_by_role('link',name='Скачать загруженный Excel').get_attribute('href')=='/api/imports/82/original'
    page.locator('.water-issues > summary').click();page.get_by_role('button',name='Пропустить',exact=True).click();page.locator('.reviewed-issues').wait_for();assert page.evaluate("decisions50['water:82']")=='skipped'
    for cat in ['chem','hydration','temperature','sst','stability','rcp','experiments','documents']:
        choose(cat);assert not page.get_by_role('button',name='Построить график').count();assert not page.get_by_text('Чтение данных из PostgreSQL.',exact=True).count();assert not page.get_by_text('Все исходные ячейки',exact=True).count();assert page.get_by_role('link',name='Скачать загруженные файлы' if cat=='documents' else 'Скачать загруженный Excel').count()==1
        if cat=='sst':assert page.locator('.blocked-issues').count()==1 and not page.get_by_role('button',name='Утвердить',exact=True).count()
        if cat in ('hydration','temperature','stability','rcp','experiments'):
            assert page.locator('.section-available.selected .section-marker').inner_text()=='✓'
            assert page.locator('.clean-issues > summary').inner_text()=='Ошибки и предупреждения · Нет замечаний'
            assert not page.get_by_role('button',name='Утвердить',exact=True).count()
            assert page.locator('.section-available.selected .node-label').evaluate('(e)=>getComputedStyle(e).color')=='rgb(38, 115, 76)'
        if cat=='hydration':assert 'Вязкость, мПа·с' in page.locator('.clean-engineering-table th').all_text_contents()
    page.evaluate('docs52=true');choose('documents');assert not page.locator('#water-source').count();assert page.get_by_role('link',name='Скачать загруженные файлы').get_attribute('href')=='/api/reports/42/documents/archive';assert page.get_by_role('button',name='report.pdf',exact=True).count()==1;assert not page.locator('.documents-summary').count();page.get_by_role('button',name='temperature.xlsx',exact=True).click();page.locator('.clean-issues').wait_for();assert page.locator('.water-issues').count()==1
    page.get_by_role('button',name='report.xlsx',exact=True).click();page.locator('.reviewed-issues').wait_for();assert not page.locator('.documents-summary').count()
    choose('hydration');wrap=page.locator('.engineering-wrap');assert wrap.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');assert page.locator('.water-panel').evaluate('(e)=>Math.abs(e.getBoundingClientRect().width-document.querySelector("#content").getBoundingClientRect().width)<2');page.set_viewport_size({'width':1050,'height':750});assert wrap.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');page.get_by_role('button',name='Скрыть дерево').click();assert not page.locator('#sidebar').is_visible();assert wrap.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1');page.get_by_role('button',name='Показать дерево').click();assert page.locator('#sidebar').is_visible();page.set_viewport_size({'width':1450,'height':820});
    if os.environ.get('GRP_WIDE_PREVIEW'):page.screenshot(path=os.environ['GRP_WIDE_PREVIEW'],full_page=True)
    page.evaluate("select('report:42:pdf')");page.locator('iframe.report-pdf-frame').wait_for();assert page.locator('.section-available.selected .section-marker').inner_text()=='✓';assert page.get_by_role('link',name='Скачать PDF').count()==1;assert not page.locator('input[type=file][aria-label="Выберите PDF отчёт"]').is_visible();assert page.locator('.pdf-actions').get_by_role('button',name='Заменить PDF').is_visible();assert page.locator('.pdf-actions').get_by_role('link',name='Открыть PDF в отдельной вкладке').is_visible()
    assert_tree_weight()
    page.evaluate("select('report:42')");assert_tree_weight()
    page.evaluate("select('journal')");assert_tree_weight()
    page.evaluate("select('report:43:water')");page.get_by_text('Данные сюда не подгружены.',exact=False).wait_for();assert not page.locator('.water-table').count();assert not page.locator('.section-empty.selected .section-marker').count();assert_tree_weight();assert not errors,errors;browser.close()
print('PASS: all report leaves, source switching, warning decisions, report-wide passport choice, reversible UI, failed save, blocked error, PDF, empty state (mocked API)')
