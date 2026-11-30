"""Photo descriptions from the Foundry vision model, for matching reports of the same spot."""
import sqlalchemy as sa
from alembic import op

revision = "040"
down_revision = "039"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "photo_descriptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence_assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(128), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("evidence_id", "model", "content_hash", name="uq_photo_description_evidence_model_hash"),
    )
    op.create_index("ix_photo_descriptions_evidence_id", "photo_descriptions", ["evidence_id"])
    op.create_index("ix_photo_descriptions_owner_id", "photo_descriptions", ["owner_id"])


def downgrade():
    op.drop_index("ix_photo_descriptions_owner_id", table_name="photo_descriptions")
    op.drop_index("ix_photo_descriptions_evidence_id", table_name="photo_descriptions")
    op.drop_table("photo_descriptions")
