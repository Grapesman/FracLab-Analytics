"""Local deletion of staging jobs and empty hierarchy nodes; no automatic cascade."""
from alembic import op
revision='0005'
down_revision='0004'
branch_labels=None
depends_on=None

def upgrade():
    op.execute('GRANT DELETE ON staging.job_assignment, staging.issue, staging.candidate, staging.import_job TO grp_app')
    op.execute('GRANT UPDATE (parser_version) ON staging.import_job TO grp_app')
    op.execute('GRANT DELETE ON core.organization, core.field, core.well, core.frac_operation, core.lab_report TO grp_app')

def downgrade():
    op.execute('REVOKE DELETE ON staging.job_assignment, staging.issue, staging.candidate, staging.import_job FROM grp_app')
    op.execute('REVOKE UPDATE (parser_version) ON staging.import_job FROM grp_app')
    op.execute('REVOKE DELETE ON core.organization, core.field, core.well, core.frac_operation, core.lab_report FROM grp_app')
