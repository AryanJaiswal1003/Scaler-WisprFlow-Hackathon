"""Bind escalation approval to a specific version and content hash."""
from alembic import op
import sqlalchemy as sa
revision = "009"
down_revision = "008"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("escalation_dossiers") as batch:
        batch.add_column(sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("approved_version", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("approved_hash", sa.String(64), nullable=True))
    # Earlier approvals did not bind a version or content hash; require review again.
    op.execute(sa.text("UPDATE escalation_dossiers SET approved = false"))

def downgrade():
    with op.batch_alter_table("escalation_dossiers") as batch:
        batch.drop_column("approved_hash")
        batch.drop_column("approved_version")
        batch.drop_column("version")
