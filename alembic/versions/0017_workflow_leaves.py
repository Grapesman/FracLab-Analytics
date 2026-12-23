"""Index source availability by leaf and retain legacy normalized records."""
from alembic import op
revision='0017'
down_revision='0016'
branch_labels=None
depends_on=None
def upgrade():
    op.execute('ALTER TABLE core.stage_file ADD COLUMN leaf TEXT')
    op.execute("ALTER TABLE staging.operation_dataset ADD COLUMN summary JSONB NOT NULL DEFAULT '{}'::jsonb")
    op.execute("""UPDATE staging.operation_dataset d SET summary=jsonb_build_object(
        'version',d.template_version,'warnings',0,'tables',
        COALESCE((SELECT jsonb_object_agg(t->>'name',
            jsonb_build_object('rows',jsonb_array_length(t->'rows'),'warnings',0))
            FROM jsonb_array_elements(d.payload->'tables') t),'{}'::jsonb))""")
    # App only needs INSERT for future rows; existing datasets are immutable.
def downgrade():
    raise RuntimeError('Restore a verified backup instead.')
