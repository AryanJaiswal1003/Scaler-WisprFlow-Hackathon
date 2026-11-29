"""Persist routing review and case snapshot; invalidate unverifiable approvals."""
from alembic import op
import sqlalchemy as sa
revision = "015"
down_revision = "014"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("complaint_drafts") as batch:
        batch.add_column(sa.Column("routing_preview", sa.JSON(), nullable=True))
    with op.batch_alter_table("citizen_cases") as batch:
        batch.add_column(sa.Column("routing_snapshot", sa.JSON(), nullable=True))
    op.execute(sa.text("UPDATE complaint_drafts SET confirmed_version = NULL WHERE NOT EXISTS (SELECT 1 FROM citizen_cases WHERE citizen_cases.draft_id = complaint_drafts.id)"))

def downgrade():
    with op.batch_alter_table("citizen_cases") as batch: batch.drop_column("routing_snapshot")
    with op.batch_alter_table("complaint_drafts") as batch: batch.drop_column("routing_preview")
