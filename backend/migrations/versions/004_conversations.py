"""Persist text-mode intake conversations."""
from alembic import op
import sqlalchemy as sa
revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("conversations", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("language", sa.String(16), nullable=False), sa.Column("state", sa.JSON(), nullable=False), sa.Column("draft_id", sa.String(36), sa.ForeignKey("complaint_drafts.id")), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_conversations_owner_id", "conversations", ["owner_id"])
    op.create_table("conversation_messages", sa.Column("id", sa.String(36), primary_key=True), sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id"), nullable=False), sa.Column("role", sa.String(16), nullable=False), sa.Column("content", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_conversation_messages_conversation_id", "conversation_messages", ["conversation_id"])

def downgrade():
    op.drop_table("conversation_messages")
    op.drop_table("conversations")
