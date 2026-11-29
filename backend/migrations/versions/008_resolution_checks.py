"""Persist deterministic resolution checks."""
from alembic import op
import sqlalchemy as sa
revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("resolution_assessments") as batch:
        batch.add_column(sa.Column("checks", sa.JSON(), nullable=False, server_default="{}"))

def downgrade():
    with op.batch_alter_table("resolution_assessments") as batch:
        batch.drop_column("checks")
