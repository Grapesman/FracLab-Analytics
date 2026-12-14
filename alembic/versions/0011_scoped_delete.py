"""Scoped deletion of report-owned engineering rows; originals stay intact."""
from alembic import op
revision='0011'
down_revision='0010'
branch_labels=None
depends_on=None
TABLES='core.recipe_component, core.recipe, core.rheology_fit, core.measurement, core.experiment, core.lab_result, core.water_sample, core.journal_test'
def upgrade():
    op.execute('GRANT DELETE ON '+TABLES+' TO grp_app')
    op.execute('GRANT UPDATE (well_id) ON raw.document_upload TO grp_app')
def downgrade():
    op.execute('REVOKE DELETE ON '+TABLES+' FROM grp_app')
    op.execute('REVOKE UPDATE (well_id) ON raw.document_upload FROM grp_app')
