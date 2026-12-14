"""Allow deletion of unreferenced RAW originals after explicit confirmation."""
from alembic import op
revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None
TABLES = 'raw.source_reference, raw.document_upload, raw.document'

def upgrade():
    op.execute('GRANT DELETE ON ' + TABLES + ' TO grp_app')

def downgrade():
    op.execute('REVOKE DELETE ON ' + TABLES + ' FROM grp_app')
