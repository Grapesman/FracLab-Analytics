"""Allow linking the immutable RAW PDF document to an existing report."""
from alembic import op
revision='0008'
down_revision='0007'
branch_labels=None
depends_on=None

def upgrade():
    op.execute('GRANT UPDATE (document_id) ON core.lab_report TO grp_app')

def downgrade():
    op.execute('REVOKE UPDATE (document_id) ON core.lab_report FROM grp_app')
