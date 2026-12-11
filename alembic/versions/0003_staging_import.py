"""Allow local application to write immutable Excel staging records, not CORE measurements."""
from alembic import op
revision='0003'
down_revision='0002'
branch_labels=None
depends_on=None

def upgrade():
    op.execute('GRANT INSERT ON raw.document,raw.document_upload,raw.source_reference,staging.import_job,staging.candidate,staging.issue TO grp_app')
    op.execute('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA raw, staging TO grp_app')
    # FOR UPDATE on document requires UPDATE privilege; restrict to one non-key column.
    op.execute('GRANT UPDATE (byte_size) ON raw.document TO grp_app')
    op.execute('CREATE INDEX IF NOT EXISTS ix_candidate_job_target_id ON staging.candidate(job_id,target,id)')

def downgrade():
    raise RuntimeError('Downgrade disabled. Restore a verified backup.')
