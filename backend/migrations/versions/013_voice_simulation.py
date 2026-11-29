"""Persist simulated voice sessions and replay-safe final turns."""
from alembic import op
import sqlalchemy as sa
revision = "013"
down_revision = "012"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("voice_sessions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id"), nullable=False), sa.Column("mode", sa.String(32), nullable=False), sa.Column("status", sa.String(32), nullable=False), sa.Column("expires_at", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_voice_sessions_owner_id", "voice_sessions", ["owner_id"])
    op.create_index("ix_voice_sessions_conversation_id", "voice_sessions", ["conversation_id"])
    op.create_table("voice_turns", sa.Column("id", sa.String(36), primary_key=True), sa.Column("session_id", sa.String(36), sa.ForeignKey("voice_sessions.id"), nullable=False), sa.Column("turn_id", sa.String(36), nullable=False), sa.Column("transcript_hash", sa.String(64), nullable=False), sa.Column("result", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("session_id", "turn_id"))
    op.create_index("ix_voice_turns_session_id", "voice_turns", ["session_id"])

def downgrade():
    op.drop_table("voice_turns")
    op.drop_table("voice_sessions")
