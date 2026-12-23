from io import BytesIO
from collections import Counter
from zipfile import ZipFile
from openpyxl import load_workbook
from app.core import stage_templates as st

def test_full_leaf_coverage_and_manifest():
    sources=st.demo_sources()
    assert len(sources)==46
    assert Counter(x['filename'].rsplit('.',1)[1] for x in sources)=={'xlsx':21,'pdf':22,'txt':3}
    leaves=st.hierarchy()
    assert len(leaves)==13
    assert sum(x['kind']=='table' for group in leaves.values() for x in group)==77
    assert sum(x['kind']=='documents' for group in leaves.values() for x in group)==13
    for section in leaves:
        raw=st.book(section,st.DEMO,True)[1]
        d=st.parse(raw,section,st.DEMO)
        summary=st.dataset_summary(d)
        assert not summary['warnings']
        assert all(summary['tables'][x['key']]['rows']>0 for x in leaves[section] if x['kind']=='table')
        for version in (st.LEGACY_VERSION,st.V2_VERSION):
            if section not in st.SCHEMAS[version]:continue
            old=st.parse(st.book(section,st.DEMO,True,version=version)[1],section,st.DEMO)
            assert old['version']==version and old['row_count']>0

def test_warning_is_scoped_to_sheet():
    raw=st.book('main',st.DEMO,True)[1]
    w=load_workbook(BytesIO(raw))
    w['Измерения']['D2']=-5
    b=BytesIO();w.save(b)
    d=st.parse(b.getvalue(),'main',st.DEMO)
    summary=st.dataset_summary(d)
    assert summary['tables']['Измерения']['warnings']>0
    assert summary['tables']['Сводка']['warnings']==0
