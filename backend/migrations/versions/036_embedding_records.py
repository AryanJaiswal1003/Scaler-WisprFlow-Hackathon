"""Persist Azure embedding metadata for semantic candidate reads."""
from alembic import op
import sqlalchemy as sa

revision = "036"
down_revision = "035"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "embedding_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_id", sa.String(36), nullable=False),
        sa.Column("modality", sa.String(16), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("vector", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source_type", "source_id", "modality", "provider", "model", "content_hash", name="uq_embedding_source_provider_hash"),
    )
    op.create_index("ix_embedding_records_owner_id", "embedding_records", ["owner_id"])
    op.create_index("ix_embedding_records_source_type", "embedding_records", ["source_type"])
    op.create_index("ix_embedding_records_source_id", "embedding_records", ["source_id"])
    op.create_index("ix_embedding_records_content_hash", "embedding_records", ["content_hash"])


def downgrade():
    op.drop_index("ix_embedding_records_content_hash", table_name="embedding_records")
    op.drop_index("ix_embedding_records_source_id", table_name="embedding_records")
    op.drop_index("ix_embedding_records_source_type", table_name="embedding_records")
    op.drop_index("ix_embedding_records_owner_id", table_name="embedding_records")
    op.drop_table("embedding_records")
