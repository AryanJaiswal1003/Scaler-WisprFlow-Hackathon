"""Track retry attempts for fair checkpoint cleanup."""
from alembic import op
import sqlalchemy as sa

revision = "026"
down_revision = "025"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("conversation_deletions", sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("conversation_deletions", sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("conversation_deletions", sa.Column("last_error_code", sa.String(64), nullable=True))


def downgrade():
    op.drop_column("conversation_deletions", "last_error_code")
    op.drop_column("conversation_deletions", "last_attempt_at")
    op.drop_column("conversation_deletions", "attempt_count")
