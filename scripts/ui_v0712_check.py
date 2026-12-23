"""Offline Chromium check for parent operation document lists and diagnostics."""
from pathlib import Path
import json
import os
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
leaves = [
    {'key': 'Пески и проппанты', 'label': 'Пески и проппанты', 'icon': 'proppant', 'kind': 'table'},
    {'key': 'documents', 'label': 'Исходные документы', 'icon': 'file', 'kind': 'documents'},
]
stage = {
    'id': 1, 'operation_id': 1, 'document_id': 300, 'stage': 0, 'section': 'water',
    'leaf': None, 'original_name': 'materials.xlsx', 'dataset_rows': 10,
    'dataset_summary': {'warnings': 1, 'tables': {'Пески и проппанты': {'rows': 10, 'warnings': 1}}},
    'created_at': '2026-01-10T10:00:00Z',
    'content_review': {'decision': None, 'document_id': 300, 'reviewed_at': None},
}
original = {
    'id': 2, 'operation_id': 1, 'document_id': 301, 'stage': 0, 'section': 'water',
    'leaf': 'Паспорта материалов', 'original_name': 'passport.csv', 'format': 'csv', 'dataset_rows': 0,
    'dataset_summary': {'warnings': 0}, 'created_at': '2026-01-10T10:05:00Z',
    'content_review': {'decision': None, 'document_id': 301, 'reviewed_at': None},
}
fixture = {'tree': {
    'objects': {
        'organization': [{'id': 1, 'name': 'DEMO'}],
        'field': [{'id': 1, 'organization_id': 1, 'name': 'DEMO-field'}],
        'well': [{'id': 1, 'field_id': 1, 'number': 'DEMO-075', 'pad': 'DEMO'}],
        'operation': [{'id': 1, 'well_id': 1, 'operation_key': 'DEMO-GRP-075'}],
        'report': [],
        'water_registries': [], 'stage_failures': [{'operation_id': 1, 'stage': 0, 'section': 'water', 'leaf': ''}],
        'stages': [], 'stage_files': [stage, original],
    },
    'counts': {'journal': 0, 'imports': 0, 'errors': 0, 'measurements': 0},
    'workflow_leaves': {'water': leaves},
}, 'stage_files': [stage, original]}

html = (ROOT / 'app/templates/index.html').read_text().replace('{{version}}', '0.7.15')
for token in ['style.css?v=0.7.15-table1', 'requirements.js?v=0.7.15', 'workflow.js?v=0.7.15', 'app.js?v=0.7.15-table1', 'charts.js?v=0.7.15', 'maintenance.js?v=0.7.15']:
    html = html.replace(f'href="/static/{token}"', '').replace(f'src="/static/{token}"', '')
mock = """
window.fixture = __FRACLAB_FIXTURE__;
const clone = value => JSON.parse(JSON.stringify(value));
window.fetch = async (url, opts={}) => {
    const f = window.fixture;
    let result;
    if (url === '/health') result = {status:'ok',version:'0.7.15'};
    else if (url === '/api/tree') result = clone(f.tree);
    else if (url.startsWith('/api/stage-files/1/dataset/table')) result = {name:'Пески и проппанты',columns:['Материал'],types:['text'],rows:[],total:0,unfiltered:0,version:'GRP_STAGE_V3',synthetic:false,warnings:[{sheet:'Пески и проппанты',row:3,message:'Проверьте партию.'}]};
    else if (url === '/api/wells/1/operations/1/issues?stage=0&section=water&leaf=') result = {attempts:[{occurred_at:'2026-01-10T10:10:00Z',details:{name:'rejected.xlsx',message:'Некорректный паспорт.'}}]};
    else if (url.startsWith('/api/document-reviews/stage_file/')) {
        const key = Number(url.split('/').pop()), state = JSON.parse(opts.body);
        const target = f.stage_files.find(x => x.id === key);
        target.content_review = {decision: state.decision, document_id: state.expected_document_id, reviewed_at: '2026-12-19T13:00:00Z'};
        f.tree.objects.stage_files = f.stage_files;
        result = {ok:true,kind:'stage_file',id:key,content_review:target.content_review};
    }
    else throw new Error('Unmocked fetch: '+url);
    return {ok:true,json:async()=>clone(result)};
};
"""
mock = mock.replace('__FRACLAB_FIXTURE__', json.dumps(fixture, ensure_ascii=False))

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
    page.evaluate("select('operation:1:water')")
    documents = page.locator('.workflow-documents-panel')
    documents.wait_for()
    assert page.locator('.workflow-documents-panel .documents-table tbody tr').count() == 2
    assert page.locator('.document-issues-panel .document-issue-details').count() == 2
    assert page.get_by_text('Исходные документы', exact=True).count() == 0
    assert page.get_by_text('Отклонённые загрузки', exact=True).count() == 1
    # Parent folder order: "Разделы и объекты" -> "Загруженные документы" -> "Ошибки и предупреждения".
    order = page.evaluate("""
        [...document.querySelectorAll('#content > section')].map(el =>
            (el.querySelector('h3') || {}).textContent === 'Разделы и объекты' ? 'sections'
            : el.classList.contains('workflow-documents-panel') ? 'documents'
            : el.classList.contains('document-issues-panel') ? 'issues' : 'other')
    """)
    assert order.index('sections') < order.index('documents') < order.index('issues'), order

    issue = page.locator('.document-issue-details').filter(has_text='passport.csv')
    issue.locator('summary').click()
    approve = issue.get_by_role('button', name='Утвердить содержимое')
    approve.wait_for()
    page.screenshot(path=os.environ.get('GRP_PREVIEW_PATH', 'grp_v0712_preview.png'), full_page=True)
    approve.click()
    page.locator('.documents-table tr').filter(has_text='passport.csv').get_by_text('Замечаний нет').wait_for()
    assert page.get_by_text('Обработанные замечания',exact=True).count()==0
    assert page.locator('.document-issues-panel > .document-issue-details').count() == 1

    expected = ['16px', '16px', '14px', '9px']
    actual = [
        page.evaluate("getComputedStyle(document.querySelector('.document-issues-panel > h3')).fontSize"),
        page.evaluate("getComputedStyle(document.querySelector('.workflow-documents-panel .water-table-head h3')).fontSize"),
        page.evaluate("getComputedStyle(document.querySelector('.documents-table .document-filename')).fontSize"),
        page.evaluate("getComputedStyle(document.querySelector('.document-issue-head'), '::before').width"),
    ]
    assert actual == expected, actual
    assert not errors, errors
    print('PASS: parent operation documents, removed documents branch, large diagnostics arrow, consistent 14px labels')
    browser.close()
