"""Permit explicitly listed operational-table truncation by local app; viewer stays read-only."""
from alembic import op
revision='0007'
down_revision='0006'
branch_labels=None
depends_on=None
TABLES='staging.job_assignment, staging.issue, staging.candidate, staging.import_job, core.recipe_component, core.recipe, core.rheology_fit, core.measurement, core.experiment, core.lab_result, core.water_sample, core.journal_test, core.lab_report, core.frac_operation, raw.source_reference, raw.document_upload, raw.document, core.well, core.field, core.organization, core.reagent'

def upgrade():
    op.execute('GRANT TRUNCATE ON '+TABLES+' TO grp_app')

def downgrade():
    op.execute('REVOKE TRUNCATE ON '+TABLES+' FROM grp_app')
