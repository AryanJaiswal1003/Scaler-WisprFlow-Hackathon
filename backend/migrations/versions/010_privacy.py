"""Add preference, consent and optional personal memory records."""
from alembic import op
import sqlalchemy as sa
revision = "010"
down_revision = "009"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("user_preferences", sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True), sa.Column("language", sa.String(16), nullable=False), sa.Column("communication", sa.String(16), nullable=False), sa.Column("accessibility", sa.JSON(), nullable=False))
    op.create_table("consent_records", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("purpose", sa.String(64), nullable=False), sa.Column("granted", sa.Boolean(), nullable=False), sa.Column("policy_version", sa.String(32), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_consent_records_user_id", "consent_records", ["user_id"])
    op.create_index("ix_consent_records_purpose", "consent_records", ["purpose"])
    op.create_table("memory_records", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("key", sa.String(64), nullable=False), sa.Column("value", sa.String(500), nullable=False), sa.Column("consent_id", sa.String(36), sa.ForeignKey("consent_records.id"), nullable=False), sa.Column("expires_at", sa.BigInteger()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_memory_records_user_id", "memory_records", ["user_id"])

def downgrade():
    op.drop_table("memory_records")
    op.drop_table("consent_records")
    op.drop_table("user_preferences")
