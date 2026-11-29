"""Add optional replay keys to officer responses without changing legacy rows."""
from alembic import op
import sqlalchemy as sa

revision = "028"
down_revision = "027"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("official_responses") as batch:
        batch.add_column(sa.Column("created_by", sa.String(36), nullable=True))
        batch.add_column(sa.Column("idempotency_key", sa.String(128), nullable=True))
        batch.add_column(sa.Column("request_hash", sa.String(64), nullable=True))
        batch.add_column(sa.Column("result_snapshot", sa.JSON(), nullable=True))
        batch.create_foreign_key("fk_official_responses_created_by", "users", ["created_by"], ["id"])
    op.create_index("uq_official_response_case_actor_key", "official_responses", ["case_id", "created_by", "idempotency_key"], unique=True)


def downgrade():
    op.drop_index("uq_official_response_case_actor_key", table_name="official_responses")
    with op.batch_alter_table("official_responses") as batch:
        batch.drop_constraint("fk_official_responses_created_by", type_="foreignkey")
        batch.drop_column("result_snapshot")
        batch.drop_column("request_hash")
        batch.drop_column("idempotency_key")
        batch.drop_column("created_by")
