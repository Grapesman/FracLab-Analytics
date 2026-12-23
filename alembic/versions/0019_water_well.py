"""Associate water registries with wells; preserve all legacy records."""
from alembic import op
revision='0019'
down_revision='0018'
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE core.water_registry_file ADD COLUMN well_id BIGINT REFERENCES core.well(id)")
    op.execute("CREATE INDEX ix_water_registry_file_well_id ON core.water_registry_file (well_id)")
    op.execute("ALTER TABLE core.water_registry_file DROP CONSTRAINT uq_water_registry_file_document_id")
    op.execute("ALTER TABLE core.water_registry_file ADD CONSTRAINT uq_water_registry_file_document_id UNIQUE NULLS NOT DISTINCT (document_id, well_id)")
    op.execute("GRANT UPDATE (well_id) ON core.water_registry_file TO grp_app")
    # These are deterministic demo passports, not a heuristic for production files.
    op.execute("""
      UPDATE core.water_registry_file r SET well_id=w.id
      FROM core.well w JOIN core.field f ON f.id=w.field_id
      JOIN core.organization o ON o.id=f.organization_id
      WHERE r.well_id IS NULL AND r.original_name='demo_water_history.xlsx'
        AND jsonb_array_length(r.rows)=1
        AND r.rows->0->>'№ пробы'='D-W1'
        AND r.rows->0->>'Комментарии'='СИНТЕТИКА'
        AND r.rows->0->>'Источник'='ДЕМО-источник'
        AND f.name='ДЕМО-месторождение' AND r.rows->0->>'Месторождение'=f.name
        AND r.rows->0->>'Заказчик'=o.name
        AND ((o.name='ДЕМО · FracLab 0.7.5' AND w.number='DEMO-075')
          OR (o.name='ДЕМО · FracLab 0.7.6' AND w.number='DEMO-076'))
    """)

def downgrade():
    raise RuntimeError('Restore a verified backup instead.')
