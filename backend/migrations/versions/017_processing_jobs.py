"""Persist image-processing requests and their idempotency keys."""
from alembic import op
import sqlalchemy as sa
revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("processing_jobs", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("target_id", sa.String(36), nullable=False), sa.Column("job_type", sa.String(32), nullable=False), sa.Column("provider", sa.String(32), nullable=False), sa.Column("consent_id", sa.String(36), sa.ForeignKey("consent_records.id")), sa.Column("idempotency_key", sa.String(128), nullable=False), sa.Column("request_hash", sa.String(64), nullable=False), sa.Column("status", sa.String(32), nullable=False), sa.Column("attempt_count", sa.Integer(), nullable=False), sa.Column("started_at", sa.BigInteger()), sa.Column("completed_at", sa.BigInteger()), sa.Column("result_reference", sa.String(36)), sa.Column("error_code", sa.String(64)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("owner_id", "idempotency_key", name="uq_job_owner_key"))
    op.create_index("ix_processing_jobs_owner_id", "processing_jobs", ["owner_id"])
    op.create_index("ix_processing_jobs_target_id", "processing_jobs", ["target_id"])
    op.create_index("ix_processing_jobs_status", "processing_jobs", ["status"])

def downgrade():
    op.drop_table("processing_jobs")
