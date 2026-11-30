"""Demo user grouping for isolated citizen/officer hackathon runs."""
import sqlalchemy as sa
from alembic import op

revision = "041"
down_revision = "040"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("users", sa.Column("demo_group_id", sa.String(64), nullable=True))
    op.create_index("ix_users_demo_group_id", "users", ["demo_group_id"])
    op.create_index("ix_users_is_demo", "users", ["is_demo"])


def downgrade():
    op.drop_index("ix_users_is_demo", table_name="users")
    op.drop_index("ix_users_demo_group_id", table_name="users")
    op.drop_column("users", "demo_group_id")
    op.drop_column("users", "is_demo")

