"""Store an explicit administrative declaration and replayable case operations."""
from alembic import op
import sqlalchemy as sa

revision = "031"
down_revision = "030"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("official_responses") as batch:
        batch.add_column(sa.Column("administrative_outcome", sa.String(32), nullable=True))
    op.create_table(
        "case_operations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("actor_id", "operation", "idempotency_key", name="uq_case_operation_actor_key"),
    )
    op.create_index("ix_case_operations_case_id", "case_operations", ["case_id"])
    op.create_index("ix_case_operations_actor_id", "case_operations", ["actor_id"])


def downgrade():
    op.drop_index("ix_case_operations_actor_id", table_name="case_operations")
    op.drop_index("ix_case_operations_case_id", table_name="case_operations")
    op.drop_table("case_operations")
    with op.batch_alter_table("official_responses") as batch:
        batch.drop_column("administrative_outcome")
