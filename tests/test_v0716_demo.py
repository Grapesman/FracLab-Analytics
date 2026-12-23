"""Full-path verification of the complete synthetic kit on a real database.

Empty database -> create hierarchy -> load all 46 documents -> every section
green (available/reviewed, zero errors and warnings) -> charts return series.

Run inside the Docker project: GRP_TEST_POSTGRES=1 python -m pytest tests/test_v0716_demo.py
or simply `python3 run.py test` (the whole integration suite).
"""
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.core import schema as s, scoped_delete, stage_templates as st, workflow
from app.core.db import engine
from app.imports import review

pytestmark = pytest.mark.skipif(os.getenv('GRP_TEST_POSTGRES') != '1', reason='Requires real migrated PostgreSQL')


def test_full_demo_path_from_empty_database():
    tag = uuid4().hex[:8]
    ctx = {**st.DEMO, 'organization': 'ДЕМО-интеграция ' + tag}
    # Report number/date stay canonical: the workbook passport must match them.
    report_number = st.DEMO_REPORT
    result = workflow.load_demo_sources(st.demo_sources(ctx=ctx), ctx, report_number)
    assert result['ok'], [r for r in result['results'] if not r['ok']]
    assert result['loaded'] == result['total'] == 46
    well, operation, report = result['well_id'], result['operation_id'], result['report_id']
    with engine().connect() as c:
        org = c.execute(select(s.well.c.field_id).where(s.well.c.id == well)).scalar_one()
        org = c.execute(select(s.field.c.organization_id).where(s.field.c.id == org)).scalar_one()
    try:
        with engine().connect() as c:
            # Every populated laboratory category is green; nothing needs review.
            states = review.section_states(c, [report])[report]
            for category in ('water', 'recipes', 'chem', 'hydration', 'temperature',
                             'sst', 'stability', 'rcp', 'documents', 'pdf'):
                assert states[category]['count'] > 0, category
                assert states[category]['state'] in ('available', 'reviewed'), (category, states[category])
            # Water registry: ten recognized samples without findings.
            registry = c.execute(select(s.water_registry_file).where(s.water_registry_file.c.well_id == well)).mappings().one()
            analysis = registry['analysis']
            assert analysis['recognized'] and len(registry['rows']) == 10
            assert analysis['errors'] == analysis['warnings'] == 0
            assert analysis['outside'] == analysis['uncertain'] == 0
            # Every operation workbook is stored with rows and zero warnings.
            datasets = c.execute(
                select(s.operation_dataset.c.summary, s.stage_file.c.section)
                .join(s.stage_file, s.stage_file.c.id == s.operation_dataset.c.stage_file_id)
                .where(s.stage_file.c.operation_id == operation)).mappings().all()
            assert len(datasets) == len(st.V3_SECTIONS) == 13
            for d in datasets:
                assert d['summary']['warnings'] == 0, d['section']
                assert d['summary']['tables'], d['section']
            # Operation time series keep their dynamics for the chart endpoint.
            for section, expected in (('main', 21), ('injection', 11), ('mini', 11)):
                key = c.execute(select(s.stage_file.c.id).join(
                    s.operation_dataset, s.operation_dataset.c.stage_file_id == s.stage_file.c.id)
                    .where(s.stage_file.c.operation_id == operation, s.stage_file.c.section == section)).scalar_one()
                points = workflow.dataset_chart(key, 'Измерения', 1)['curves'][0]['points']
                assert len(points) == expected and points[-1][0] > points[0][0]
        # Laboratory measurements are chartable through the public API.
        client = TestClient(app)
        response = client.post('/api/charts', json={
            'kind': 'custom', 'report_id': report, 'x': 'elapsed_min',
            'y': 'viscosity_mpas', 'selected': None, 'custom_mode': 'line'})
        assert response.status_code == 200, response.text
        curves = response.json()['curves']
        total = sum(len(curve['points']) for curve in curves)
        assert len(curves) >= 4 and total >= 80, (len(curves), total)
    finally:
        scoped_delete.remove('organization', org, scoped_delete.preview('organization', org)['token'])
