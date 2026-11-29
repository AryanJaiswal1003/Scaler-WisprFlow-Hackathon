"""Store officer-provided task evidence and response associations."""
from alembic import op
import sqlalchemy as sa
revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("task_evidence", sa.Column("id", sa.String(36), primary_key=True), sa.Column("task_id", sa.String(36), sa.ForeignKey("department_tasks.id"), nullable=False), sa.Column("uploader_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("data", sa.LargeBinary(), nullable=False), sa.Column("media_type", sa.String(64), nullable=False), sa.Column("sha256", sa.String(64), nullable=False), sa.Column("width", sa.Integer(), nullable=False), sa.Column("height", sa.Integer(), nullable=False), sa.Column("description", sa.String(1000), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_task_evidence_task_id", "task_evidence", ["task_id"])
    op.create_table("response_evidence", sa.Column("response_id", sa.String(36), sa.ForeignKey("official_responses.id"), primary_key=True), sa.Column("evidence_id", sa.String(36), sa.ForeignKey("task_evidence.id"), primary_key=True))

def downgrade():
    op.drop_table("response_evidence")
    op.drop_table("task_evidence")
