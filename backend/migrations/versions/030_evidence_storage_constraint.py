"""Enforce exactly one backing storage location per evidence asset."""
from alembic import op

revision = "030"
down_revision = "029"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("evidence_assets", "task_evidence"):
        with op.batch_alter_table(table) as batch:
            batch.create_check_constraint(f"ck_{table}_one_storage", "(data IS NOT NULL AND storage_object_id IS NULL) OR (data IS NULL AND storage_object_id IS NOT NULL)")


def downgrade():
    for table in ("evidence_assets", "task_evidence"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"ck_{table}_one_storage", type_="check")
