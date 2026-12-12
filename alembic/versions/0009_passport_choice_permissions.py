"""Allow the application to update only the identity columns of a report."""
from alembic import op
revision='0009'
down_revision='0008'
branch_labels=None
depends_on=None

def upgrade():
    op.execute('GRANT UPDATE (well_id, report_number, report_date) ON core.lab_report TO grp_app')

def downgrade():
    op.execute('REVOKE UPDATE (well_id, report_number, report_date) ON core.lab_report FROM grp_app')
