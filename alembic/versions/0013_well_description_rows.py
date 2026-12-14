"""Add optional structured well description; preserve all existing notes."""
from alembic import op
revision='0013'
down_revision='0012'
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE core.well ADD COLUMN description_rows JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(description_rows) = 'array')")
    op.execute('GRANT UPDATE (description_rows) ON core.well TO grp_app')

def downgrade():
    raise RuntimeError('Restore a verified backup instead.')
