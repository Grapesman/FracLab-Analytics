"""Offline Chromium check for v0.7.15 per-file diagnostics and content review.

The laboratory PDF is always a successful upload and never requires content
confirmation; review persistence is verified on a stage original instead.
"""
from pathlib import Path
import json
import os
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
water_review = {'decision': None, 'document_id': 200, 'reviewed_at': None}
stage_review = {'decision': None, 'document_id': 300, 'reviewed_at': None}
lab_doc = {
    'job_id': 10, 'report_id': 1, 'purpose': 'report', 'original_name': 'report.xlsx',
    'integrity_ok': True, 'section_rows': 1, 'passport_mismatch': {},
    'warning_review': {'blocked': False, 'warning_count': 1, 'error_count': 0,
                       'can_review': True, 'decision': None, 'revision': 'r1'},
}
water = {
    'id': 1, 'document_id': 200, 'well_id': 1, 'original_name': 'water.xlsx',
    'rows': [{'№ пробы': 'D-W1', 'Заказчик': 'DEMO', 'Дата отбора': '2026-01-10',
              'Месторождение': 'DEMO', 'Источник': 'DEMO', 'Лист': '2026', 'Строка': 4}],
    'analysis': {'recognized': True, 'count': 1, 'sheets': [], 'errors': 0, 'warnings': 1,
                 'outside': 0, 'uncertain': 0, 'issues': [
                     {'severity': 'warning', 'sheet': '2026', 'row': 4,
                      'parameter': 'pH', 'message': 'Результат требует проверки.'}],
                 'range_checks': []},
    'content_review': water_review,
}
stage = {
    'id': 1, 'operation_id': 1, 'document_id': 300, 'stage': 1, 'section': 'water',
    'leaf': 'Паспорта материалов', 'original_name': 'material.csv', 'format': 'csv', 'dataset_rows': 0,
    'dataset_summary': {'warnings': 0}, 'created_at': '2026-01-10T10:00:00Z',
    'content_review': stage_review,
}
report = {
    'id': 1, 'well_id': 1, 'report_number': 'DEMO-LAB-075', 'report_date': '2026-01-10',
    'operation_id': 1, 'revision_no': 1, 'formation_temp_c': 85,
    'sections': {'pdf': {'state': 'available', 'count': 1}},
}
tree = {
    'objects': {
        'organization': [{'id': 1, 'name': 'DEMO'}],
        'field': [{'id': 1, 'organization_id': 1, 'name': 'DEMO-field'}],
        'well': [{'id': 1, 'field_id': 1, 'number': 'DEMO-075', 'pad': 'DEMO'}, {'id': 2, 'field_id': 1, 'number': 'OTHER', 'pad': 'DEMO'}],
        'operation': [{'id': 1, 'well_id': 1, 'operation_key': 'DEMO-GRP-075'}, {'id': 2, 'well_id': 2, 'operation_key': 'OTHER-GRP'}],
        'report': [report],
        'water_registries': [{'id': 1, 'document_id': 200, 'well_id': 1, 'row_count': 1,
                              'recognized': True, 'errors': 0, 'warnings': 1,
                              'outside': 0, 'uncertain': 0, 'content_review': water_review}],
        'stage_failures': [], 'stages': [], 'stage_files': [stage, {**stage, 'id': 2, 'document_id': 301, 'original_name': 'material.pdf', 'format': 'pdf'}, {**stage, 'id': 3, 'operation_id': 2, 'document_id': 302, 'original_name': 'other-well.pdf', 'format': 'pdf'}, {**stage, 'id': 4, 'document_id': 303, 'original_name': 'material.txt', 'format': 'txt'}],
    },
    'counts': {'journal': 0, 'imports': 1, 'errors': 0, 'measurements': 0},
    'workflow_leaves': {'water': [{'key':'Паспорта материалов','label':'Паспорта качества материалов','icon':'checkdoc','kind':'table'}]},
}
fixture = {'tree': tree, 'water': water, 'pdf': {
    'attached': True, 'name': 'lab.pdf', 'document_id': 100,
}, 'lab_doc': lab_doc}

html = (ROOT / 'app/templates/index.html').read_text().replace('{{version}}', '0.7.15')
for line in [
    '<link rel="stylesheet" href="/static/style.css?v=0.7.15-table1">',
    '<script defer src="/static/requirements.js?v=0.7.15"></script>',
    '<script defer src="/static/workflow.js?v=0.7.15"></script>',
    '<script defer src="/static/app.js?v=0.7.15-table1"></script>',
    '<script defer src="/static/charts.js?v=0.7.15"></script>',
    '<script defer src="/static/maintenance.js?v=0.7.15"></script>',
]:
    html = html.replace(line, '')

mock = """
window.fixture = FIXTURE;
const clone = value => JSON.parse(JSON.stringify(value));
window.fetch = async (url, opts={}) => {
    const f = window.fixture;
    let result;
    if (url === '/api/tree') result = clone(f.tree);
    else if (url === '/api/water-history?well_id=1') result = {files:[clone(f.water)]};
    else if (url === '/api/reports/1/preview/documents') result = {documents:[clone(f.lab_doc)],rows:[],total:1};
    else if (url === '/api/reports/1/pdf') result = clone(f.pdf);
    else if (url.includes('/issues?stage=')) result = {attempts:[]};
    else if (url.startsWith('/api/imports/10?kind=issues')) result = {total:1,rows:[{severity:'warning',sheet:'Состав воды',cell:'C4',message:'Проверьте исходное значение.'}]};
    else if (url === '/api/reports/1/category/water') result = {rows:[]};
    else if (url.startsWith('/api/reports/1/preview/water')) result = {documents:[clone(f.lab_doc)],rows:[{sheet:'Состав воды',target:'water',status:'validated',values:{name:'pH',value:7,unit:'ед. pH'}}],total:1};
    else if (url.startsWith('/api/charts/catalog?')) {
        const scope=new URLSearchParams(url.split('?')[1]); window.lastCatalog={field:scope.get('field_id'),report:scope.get('report_id')};
        result={catalog:[{id:'stability-1',purpose:'stability',target:'normalized_measurement'},{id:'temperature-1',purpose:'temperature',target:'temperature_curve'}],fields:{elapsed_min:'Время, мин',viscosity_mpas:'Вязкость, сП'},sources:[],notes:['Отчёт ID 1: в истории импорта есть расхождения паспорта Excel и реквизитов отчёта.']};
    } else if (url==='/api/charts') {
        window.lastChart=JSON.parse(opts.body);
        result={axes:['Время, мин','Вязкость, сП',null,null],curves:[{label:'Испытание',points:[[0,100,1],[10,70,2]],axis:'left',mode:'line',group:0}],notes:['Отчёт ID 1: в истории импорта есть расхождения паспорта Excel и реквизитов отчёта.'],records:[]};
    }
    else if (url.startsWith('/api/document-reviews/')) {
        const [kind,key] = url.split('/').slice(-2), body = JSON.parse(opts.body), state = {decision:body.decision,document_id:body.expected_document_id,reviewed_at:'2026-12-19T12:00:00Z'};
        if (kind === 'water_registry_file') { f.water.content_review=state; f.tree.objects.water_registries[0].content_review=state; }
        if (kind === 'stage_file') f.tree.objects.stage_files[0].content_review=state;
        result = {ok:true,kind,id:Number(key),content_review:state};
    }
    else throw new Error('Unmocked fetch: '+url);
    return {ok:true,json:async()=>clone(result)};
};
""".replace('FIXTURE', json.dumps(fixture, ensure_ascii=False))

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH', '/usr/bin/chromium'), headless=True, args=['--no-sandbox'])
    page = browser.new_page(viewport={'width': 1440, 'height': 1050})
    page.set_default_timeout(7000)
    errors = []
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.on('dialog', lambda dialog: dialog.accept())
    page.set_content(html)
    page.add_style_tag(content=(ROOT / 'app/static/style.css').read_text())
    page.add_script_tag(content=mock)
    for name in ['requirements.js', 'workflow.js', 'app.js', 'charts.js', 'maintenance.js']:
        page.add_script_tag(content=(ROOT / 'app/static' / name).read_text())
    page.get_by_text('PostgreSQL подключён', exact=True).wait_for()
    for folder in ['root','organization:1','field:1','well:1','well:1:lab',
                   'well:1:lab:reports','well:1:lab:recipes','report:1',
                   'well:1:ops','operation:1','operation:1:common',
                   'operation:1:stage:1','operation:1:stage:1:water',
                   'operation:1:stage:1:group:preparation']:
        page.evaluate("select("+json.dumps(folder)+")")
        page.locator('.document-issues-panel').wait_for()
        order=page.evaluate("[...document.querySelectorAll('#content > section')].slice(0,3).map(x=>x.querySelector('h3')?.textContent)")
        assert order[0]=='Разделы и объекты' and order[1].startswith('Загруженные документы') and order[2]=='Ошибки и предупреждения', (folder,order)
        assert page.get_by_text('структурированных строк',exact=False).count()==0
        assert page.locator('.input-documents-panel .error').count()==0, folder
        assert page.locator('.document-issue-details').filter(has_text='material.pdf').count()==0, folder
        assert page.locator('.document-issue-details').filter(has_text='material.txt').count()==0, folder
        assert page.locator('.documents-table tr').filter(has_text='other-well.pdf').count()==(1 if folder in ['root','organization:1','field:1'] else 0), folder

    page.evaluate("select('well:1:lab:water')")
    page.locator('.input-documents-panel').wait_for()
    page.locator('.document-issues-panel').wait_for()
    assert page.locator('.document-issue-details').count() == 3
    assert page.get_by_text('Требуется проверка содержимого', exact=True).count() == 0
    # The laboratory PDF is always a successful upload: listed as clean,
    # never among the review items, with no confirmation button.
    assert page.locator('.input-documents-panel').filter(has_text='lab.pdf').count() == 1
    assert page.locator('.document-issue-details').filter(has_text='lab.pdf').count() == 0
    assert page.locator('.document-issue-details').filter(has_text='material.pdf').count() == 0
    assert page.locator('.documents-table tr').filter(has_text='material.pdf').get_by_text('Замечаний нет').count() == 1
    page.screenshot(path=os.environ.get('GRP_PREVIEW_PATH', 'grp_v0711_preview.png'), full_page=True)
    # Stage originals still require and persist content confirmation.
    assert page.locator('.documents-table tr').filter(has_text='material.txt').get_by_text('Замечаний нет').count()==1
    material = page.locator('.document-issue-details').filter(has_text='material.csv')
    material.locator('summary').click()
    approve = material.get_by_role('button', name='Утвердить содержимое')
    approve.wait_for()
    approve.click()
    page.locator('.documents-table tr').filter(has_text='material.csv').get_by_text('Замечаний нет').wait_for()
    assert page.locator('.document-issues-panel > .document-issue-details').count() == 2
    assert page.locator('.document-issue-details').filter(has_text='material.csv').count()==0
    assert page.get_by_text('Обработанные замечания', exact=True).count()==0

    page.evaluate("select('operation:1:stage:1:water:Паспорта материалов')")
    page.locator('#water-source').select_option('2')
    page.locator('.diagnostics-panel .quiet-diagnostics').wait_for()
    assert page.locator('.diagnostics-panel details').count()==0
    page.locator('#water-source').select_option('4')
    page.locator('.diagnostics-panel .quiet-diagnostics').wait_for()
    assert page.locator('.diagnostics-panel details').count()==0
    assert page.locator('.diagnostics-panel .approve-warning').count()==0

    page.evaluate("select('report:1:water')")
    page.locator('#engineering-diagnostics').wait_for()
    assert page.evaluate("document.querySelector('#engineering-diagnostics').previousElementSibling.id") == 'waterpanel'
    page.evaluate("select('well:1:lab:water:history')")
    page.locator('.diagnostics-panel .water-issues').wait_for()
    assert page.locator('.diagnostics-panel').count() == 1
    # A clean water registry, clean Excel section, reviewed Excel and PDF have the same inert block.
    page.evaluate("window.fixture.water.analysis.warnings=0;window.fixture.water.analysis.issues=[]")
    page.evaluate("select('well:1:lab:water:history')")
    page.locator('.diagnostics-panel .quiet-diagnostics').wait_for()
    assert page.locator('.diagnostics-panel details').count()==0
    assert page.locator('.diagnostics-panel').inner_text().endswith('Замечаний нет')
    page.evaluate("window.fixture.lab_doc.warning_review.warning_count=0;window.fixture.lab_doc.warning_review.can_review=false")
    page.evaluate("select('report:1:water')")
    page.locator('#engineering-diagnostics .quiet-diagnostics').wait_for()
    assert page.locator('#engineering-diagnostics details').count()==0
    page.evaluate("window.fixture.lab_doc.warning_review.warning_count=1;window.fixture.lab_doc.warning_review.decision='approved'")
    page.evaluate("select('report:1:water')")
    page.locator('#engineering-diagnostics .quiet-diagnostics').wait_for()
    assert page.locator('#engineering-diagnostics details').count()==0
    page.evaluate("select('report:1:pdf')")
    page.locator('.diagnostics-panel .quiet-diagnostics').wait_for()
    assert page.locator('.diagnostics-panel details').count()==0
    assert page.locator('.diagnostics-panel').inner_text().endswith('Замечаний нет')
    if os.environ.get('GRP_CLEAN_PREVIEW_PATH'):page.screenshot(path=os.environ['GRP_CLEAN_PREVIEW_PATH'],full_page=True)
    page.evaluate("data.objects.field.push({id:2,organization_id:1,name:'Второе месторождение'}); data.objects.well.push({id:3,field_id:2,number:'03'}); data.objects.report.push({id:2,well_id:3,report_number:'ВТОРОЙ',report_date:'2026-02-01',sections:{}});build();openCharts()")
    page.get_by_role('button',name='Построить',exact=True).wait_for()
    assert page.locator('.chart-controls select:visible').count()==3
    assert page.locator('.chart-controls button:visible').count()==1
    assert page.locator('.chart-controls input:visible').count()==0
    if os.environ.get('GRP_CHART_PREVIEW_PATH'):page.screenshot(path=os.environ['GRP_CHART_PREVIEW_PATH'],full_page=True)
    field=page.get_by_label('Месторождение',exact=True);report=page.get_by_label('Отчёт',exact=True)
    field.select_option('1')
    assert report.locator('option').count()==2
    assert 'DEMO-LAB-075' in report.locator('option').nth(1).inner_text()
    assert 'DEMO-field' not in report.locator('option').nth(1).inner_text()
    report.select_option('1')
    page.get_by_role('button',name='Построить',exact=True).click()
    page.locator('.chart-plot svg').wait_for()
    assert page.evaluate('lastChart.field_id===1&&lastChart.report_id===1&&lastChart.selected.length===1&&lastChart.selected[0]==="stability-1"&&!lastChart.confirmed_brookfield')
    assert page.get_by_text('Отчёт ID 1:',exact=False).count()==0
    field.select_option('2')
    assert report.input_value()==''
    assert report.locator('option').count()==2
    assert 'ВТОРОЙ' in report.locator('option').nth(1).inner_text()
    assert not page.locator('.chart-result').is_visible()
    page.get_by_label('Готовый график').select_option('custom')
    assert page.get_by_label('Ось X',exact=True).is_visible()
    assert not errors, errors
    print('PASS: clean and reviewed diagnostics, automatic PDF/TXT, scoped chart filters and construction, no JavaScript errors')
    browser.close()
