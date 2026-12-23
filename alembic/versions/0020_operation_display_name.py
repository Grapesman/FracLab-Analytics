"""Presentation label for operation, preserving its canonical import passport."""
from alembic import op
revision='0020'
down_revision='0019'
branch_labels=None
depends_on=None

def upgrade():
    op.execute('ALTER TABLE core.frac_operation ADD COLUMN display_name TEXT')
    op.execute('GRANT UPDATE (display_name) ON core.frac_operation TO grp_app')

def downgrade():
    raise RuntimeError('Restore a backup instead of discarding user display names.')
