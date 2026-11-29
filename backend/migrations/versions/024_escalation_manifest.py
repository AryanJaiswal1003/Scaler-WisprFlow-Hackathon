"""Bind new structured source manifests to escalation approval."""
from alembic import op
import sqlalchemy as sa

revision = "024"
down_revision = "023"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("escalation_dossiers", sa.Column("source_manifest", sa.JSON(), nullable=True))
    op.add_column("escalation_exports", sa.Column("format", sa.String(16), nullable=False, server_default="text"))


def downgrade():
    op.drop_column("escalation_exports", "format")
    op.drop_column("escalation_dossiers", "source_manifest")
