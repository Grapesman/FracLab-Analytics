"""Non-destructive report associations and purpose metadata."""
from alembic import op
revision='0004'
down_revision='0003'
branch_labels=None
depends_on=None

STATEMENTS=["CREATE TABLE staging.job_assignment (\n\tjob_id BIGINT NOT NULL, \n\treport_id BIGINT, \n\tpurpose TEXT NOT NULL, \n\tconfirmed BOOLEAN DEFAULT 'false' NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tCONSTRAINT pk_job_assignment PRIMARY KEY (job_id), \n\tCONSTRAINT fk_job_assignment_job_id_import_job FOREIGN KEY(job_id) REFERENCES staging.import_job (id), \n\tCONSTRAINT fk_job_assignment_report_id_lab_report FOREIGN KEY(report_id) REFERENCES core.lab_report (id)\n)", 'CREATE INDEX ix_job_assignment_report_id ON staging.job_assignment (report_id)', 'GRANT SELECT ON staging.job_assignment TO grp_app,grp_viewer', 'GRANT INSERT, UPDATE ON staging.job_assignment TO grp_app']

def upgrade():
    for stmt in STATEMENTS:op.execute(stmt)

def downgrade():
    raise RuntimeError('Restore a verified backup instead.')
