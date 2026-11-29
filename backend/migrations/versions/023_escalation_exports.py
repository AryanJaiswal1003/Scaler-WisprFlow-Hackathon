"""Track escalation creation keys and prepared exports."""
from alembic import op
import sqlalchemy as sa

revision = "023"
down_revision = "022"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("escalation_dossiers", sa.Column("creation_key", sa.String(128), nullable=True))
    op.create_index("uq_escalation_case_creation_key", "escalation_dossiers", ["case_id", "creation_key"], unique=True)
    op.create_table("escalation_exports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("escalation_id", sa.String(36), sa.ForeignKey("escalation_dossiers.id"), nullable=False),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_escalation_exports_escalation_id", "escalation_exports", ["escalation_id"])


def downgrade():
    op.drop_index("ix_escalation_exports_escalation_id", table_name="escalation_exports")
    op.drop_table("escalation_exports")
    op.drop_index("uq_escalation_case_creation_key", table_name="escalation_dossiers")
    op.drop_column("escalation_dossiers", "creation_key")
