from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql
from app.core.schema import metadata,lab_report,well,measurement
from pathlib import Path
import runpy

def test_schemas_and_model_migration_agree():
    migration=runpy.run_path(str(Path(__file__).parents[1]/'alembic/versions/0001_initial.py'))
    sql=migration['STATEMENTS']+runpy.run_path(str(Path(__file__).parents[1]/'alembic/versions/0004_review_links.py'))['STATEMENTS']
    assert {t.schema for t in metadata.tables.values()}=={'raw','staging','core','audit'}
    assert 'CREATE SCHEMA analytics' in sql
    for t in metadata.sorted_tables:
        ddl=str(CreateTable(t).compile(dialect=postgresql.dialect())).strip()
        # The immutable initial migration predates the additive 0006 note columns.
        if t.name in ('well','frac_operation'):
            ddl='\n'.join(line for line in ddl.splitlines() if line.strip() not in ('description TEXT,','operations_description TEXT,'))
        if t.name in ('organization','field','well','lab_report'):
            ddl='\n'.join(line for line in ddl.splitlines() if line.strip()!='display_name TEXT,')
        # 0013 adds the structured description without rewriting initial DDL.
        if t.name=='well':
            ddl='\n'.join(line for line in ddl.splitlines() if not line.strip().startswith('description_rows '))
        assert ddl in sql
    assert len(metadata.tables)==24

def test_optional_same_well_operation():
    assert lab_report.c.operation_id.nullable
    ddl=str(CreateTable(lab_report).compile(dialect=postgresql.dialect()))
    assert 'FOREIGN KEY(operation_id, well_id) REFERENCES core.frac_operation (id, well_id)' in ddl
    assert 'NULLS NOT DISTINCT' in ddl

def test_source_row_key():
    ddl=str(CreateTable(measurement).compile(dialect=postgresql.dialect()))
    assert 'UNIQUE (experiment_id, source_row)' in ddl
    assert str(well.c.number.type)=='TEXT'
