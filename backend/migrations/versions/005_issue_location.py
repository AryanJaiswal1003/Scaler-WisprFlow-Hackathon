"""Add optional location provenance and public issue consent."""
from alembic import op
import sqlalchemy as sa
revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None

def upgrade():
    for table in ("complaint_drafts", "infrastructure_issues"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("latitude", sa.Float(), nullable=True))
            batch.add_column(sa.Column("longitude", sa.Float(), nullable=True))
            batch.add_column(sa.Column("location_source", sa.String(32), nullable=True))
            batch.add_column(sa.Column("location_uncertainty_m", sa.Float(), nullable=True))
            batch.add_column(sa.Column("public_issue", sa.Boolean(), nullable=False, server_default=sa.false()))

def downgrade():
    for table in ("infrastructure_issues", "complaint_drafts"):
        with op.batch_alter_table(table) as batch:
            for name in ("public_issue", "location_uncertainty_m", "location_source", "longitude", "latitude"):
                batch.drop_column(name)
