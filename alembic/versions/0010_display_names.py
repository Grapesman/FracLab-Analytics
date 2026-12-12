"""Optional display labels, independent of canonical engineering identity."""
from alembic import op
revision='0010'
down_revision='0009'
branch_labels=None
depends_on=None
TABLES=('organization','field','well','lab_report')

def upgrade():
    for t in TABLES:
        op.execute(f'ALTER TABLE core.{t} ADD COLUMN display_name TEXT')
        op.execute(f'GRANT UPDATE (display_name) ON core.{t} TO grp_app')

def downgrade():
    raise RuntimeError('Restore a verified backup instead of discarding user display names.')
