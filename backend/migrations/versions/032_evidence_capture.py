"""Store capture metadata read from an uploaded photograph."""
from alembic import op
import sqlalchemy as sa

revision = "032"
down_revision = "031"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("evidence_assets") as batch:
        batch.add_column(sa.Column("capture", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("evidence_assets") as batch:
        batch.drop_column("capture")
