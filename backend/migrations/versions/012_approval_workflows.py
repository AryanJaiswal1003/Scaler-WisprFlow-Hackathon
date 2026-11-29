"""Track ownership and domain state of graph approval workflows."""
from alembic import op
import sqlalchemy as sa
revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("approval_workflows", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("draft_id", sa.String(36), sa.ForeignKey("complaint_drafts.id"), nullable=False), sa.Column("draft_version", sa.Integer(), nullable=False), sa.Column("status", sa.String(20), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_approval_workflows_owner_id", "approval_workflows", ["owner_id"])
    op.create_index("ix_approval_workflows_draft_id", "approval_workflows", ["draft_id"])

def downgrade():
    op.drop_table("approval_workflows")
