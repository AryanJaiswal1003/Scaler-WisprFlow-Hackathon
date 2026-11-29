"""Bind new voice turns to their conversation revision."""
from alembic import op
import sqlalchemy as sa

revision = "020"
down_revision = "019"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("voice_turns", sa.Column("expected_revision", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("voice_turns", "expected_revision")
