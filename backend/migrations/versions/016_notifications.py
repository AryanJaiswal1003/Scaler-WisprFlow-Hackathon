"""Create idempotent case notification records."""
from alembic import op
import sqlalchemy as sa
revision = "016"
down_revision = "015"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("outbox_events") as batch:
        batch.add_column(sa.Column("failed_at", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("failure_code", sa.String(64)))
    op.create_table("notifications", sa.Column("id", sa.String(36), primary_key=True), sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("outbox_event_id", sa.String(36), sa.ForeignKey("outbox_events.id"), nullable=False, unique=True), sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False), sa.Column("message", sa.String(500), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("read_at", sa.DateTime(timezone=True)))
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])

def downgrade():
    op.drop_table("notifications")
    with op.batch_alter_table("outbox_events") as batch:
        batch.drop_column("failure_code")
        batch.drop_column("failed_at")
