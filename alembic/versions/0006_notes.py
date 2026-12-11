"""User notes on wells and operations; no destructive migration."""
from alembic import op
revision='0006'
down_revision='0005'
branch_labels=None
depends_on=None

def upgrade():
    op.execute('ALTER TABLE core.well ADD COLUMN description TEXT, ADD COLUMN operations_description TEXT')
    op.execute('ALTER TABLE core.frac_operation ADD COLUMN description TEXT')
    op.execute('GRANT UPDATE (description, operations_description) ON core.well TO grp_app')
    op.execute('GRANT UPDATE (description) ON core.frac_operation TO grp_app')

def downgrade():
    raise RuntimeError('Restore a verified backup instead.')
