"""Store revocable refresh sessions and login throttling events."""
from alembic import op
import sqlalchemy as sa
revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("auth_sessions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("refresh_hash", sa.String(64), nullable=False, unique=True), sa.Column("expires_at", sa.BigInteger(), nullable=False), sa.Column("revoked", sa.Boolean(), nullable=False))
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table("login_attempts", sa.Column("id", sa.String(36), primary_key=True), sa.Column("source_hash", sa.String(64), nullable=False), sa.Column("attempted_at", sa.BigInteger(), nullable=False))
    op.create_index("ix_login_attempts_source_hash", "login_attempts", ["source_hash"])
    op.create_index("ix_login_attempts_attempted_at", "login_attempts", ["attempted_at"])

def downgrade():
    op.drop_table("login_attempts")
    op.drop_table("auth_sessions")
