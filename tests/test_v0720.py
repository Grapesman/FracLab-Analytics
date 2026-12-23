from collections import defaultdict
from io import BytesIO
from fastapi import UploadFile
from app.core import charts, extended_demo as demo, bundle_import as bundle
from app.imports.validate import analyze


def test_recorded_time_over_interval():
    rows=[dict(row=i, values=dict(interval='00:01.0',test_time=t)) for i,t in enumerate(['00:00:01','00:00:03'])]
    assert charts.brookfield(rows)[1]['values']['elapsed_min']==3/60


def test_demo_curves_and_tolerance():
    raw=demo.archive(True,demo.NEW)
    edition,files=bundle.validate_package([UploadFile(filename='demo.zip',file=BytesIO(raw))])
    assert edition==demo.NEW and len(files)==64
    for f in files:
        if f['kind']!='lab':continue
        parsed=analyze(f['data'])
        assert not parsed.summary()['errors'],f['filename']
        kind=f['purpose']
        if kind in ('report','journal'):continue
        groups=defaultdict(list)
        for r in parsed.candidates:groups[r['values']['series']].append(r)
        series=[dict(job_id=1,target=rows[0]['target'],sheet=rows[0]['sheet'],label=k,rows=rows,
                     report_number='test',report_id=1,well='test',original_name='test',purpose=kind)
                for k,rows in groups.items()]
        data=dict(series=series,notes=[],water=[])
        if kind in ('temperature','hydration'):
            ref=next(s for s in series if 'референс' in s['label'])
            j=charts.build(data,kind,reference_id=charts.series_id(ref))
            assert len(j['curves'][0]['outside'])==2
        else:
            j=charts.build(data,kind)
            assert len(j['curves'][0]['points'])>=200
            assert {c['axis'] for c in j['curves']}=={'left','right','shear'}
