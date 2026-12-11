"""Allow the hierarchy form to fill missing optional metadata; no schema/data rewrite."""
from alembic import op
revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('GRANT UPDATE (pad) ON core.well TO grp_app')
    op.execute('GRANT UPDATE (operation_date) ON core.frac_operation TO grp_app')
    op.execute('GRANT UPDATE (formation_temp_c) ON core.lab_report TO grp_app')


def downgrade():
    op.execute('REVOKE UPDATE (pad) ON core.well FROM grp_app')
    op.execute('REVOKE UPDATE (operation_date) ON core.frac_operation FROM grp_app')
    op.execute('REVOKE UPDATE (formation_temp_c) ON core.lab_report FROM grp_app')
