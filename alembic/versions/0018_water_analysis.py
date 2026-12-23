"""Retain range rows, sheet metadata and diagnostics for the water registry."""
from alembic import op
revision='0018'
down_revision='0017'
branch_labels=None
depends_on=None

def upgrade():
    op.execute("ALTER TABLE core.water_registry_file ADD COLUMN analysis JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("GRANT UPDATE (analysis) ON core.water_registry_file TO grp_app")

def downgrade():
    raise RuntimeError('Restore a verified backup instead.')
