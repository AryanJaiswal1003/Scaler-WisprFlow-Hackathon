"""Track checkpoint cleanup after conversation deletion."""
from alembic import op
import sqlalchemy as sa

revision = "025"
down_revision = "024"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("conversation_deletions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("conversation_id", sa.String(36), nullable=False, unique=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_conversation_deletions_owner_id", "conversation_deletions", ["owner_id"])
    op.create_index("ix_conversation_deletions_status", "conversation_deletions", ["status"])


def downgrade():
    op.drop_index("ix_conversation_deletions_status", table_name="conversation_deletions")
    op.drop_index("ix_conversation_deletions_owner_id", table_name="conversation_deletions")
    op.drop_table("conversation_deletions")
