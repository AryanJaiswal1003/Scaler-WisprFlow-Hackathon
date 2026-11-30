"""Retired refresh-token hashes for reuse detection (BE-14)."""
import sqlalchemy as sa
from alembic import op

revision = "039"
down_revision = "038"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "retired_refresh_tokens",
        sa.Column("refresh_hash", sa.String(64), primary_key=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("auth_sessions.id"), nullable=False),
        sa.Column("retired_at", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_retired_refresh_tokens_session_id", "retired_refresh_tokens", ["session_id"])
    op.create_index("ix_retired_refresh_tokens_retired_at", "retired_refresh_tokens", ["retired_at"])


def downgrade():
    op.drop_index("ix_retired_refresh_tokens_retired_at", table_name="retired_refresh_tokens")
    op.drop_index("ix_retired_refresh_tokens_session_id", table_name="retired_refresh_tokens")
    op.drop_table("retired_refresh_tokens")
