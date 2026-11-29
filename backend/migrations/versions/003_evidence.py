"""Store private, sanitized evidence and its assessments."""
from alembic import op
import sqlalchemy as sa

revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("evidence_assets", sa.Column("id", sa.String(36), primary_key=True), sa.Column("draft_id", sa.String(36), sa.ForeignKey("complaint_drafts.id"), nullable=False), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("data", sa.LargeBinary(), nullable=False), sa.Column("media_type", sa.String(64), nullable=False), sa.Column("sha256", sa.String(64), nullable=False), sa.Column("width", sa.Integer(), nullable=False), sa.Column("height", sa.Integer(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_evidence_assets_draft_id", "evidence_assets", ["draft_id"])
    op.create_index("ix_evidence_assets_owner_id", "evidence_assets", ["owner_id"])
    op.create_table("evidence_assessments", sa.Column("id", sa.String(36), primary_key=True), sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence_assets.id", ondelete="CASCADE"), nullable=False), sa.Column("result", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_evidence_assessments_evidence_id", "evidence_assessments", ["evidence_id"])

def downgrade():
    op.drop_table("evidence_assessments")
    op.drop_table("evidence_assets")
