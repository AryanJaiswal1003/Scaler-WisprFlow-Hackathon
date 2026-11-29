"""Add tracked private objects without moving existing image bytes."""
from alembic import op
import sqlalchemy as sa

revision = "029"
down_revision = "028"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("stored_objects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("object_key", sa.String(512), nullable=False, unique=True),
        sa.Column("namespace", sa.String(64), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_stored_objects_owner_id", "stored_objects", ["owner_id"])
    op.create_index("ix_stored_objects_state", "stored_objects", ["state"])
    for table in ("evidence_assets", "task_evidence"):
        with op.batch_alter_table(table) as batch:
            batch.alter_column("data", existing_type=sa.LargeBinary(), nullable=True)
            batch.add_column(sa.Column("storage_object_id", sa.String(36), nullable=True))
            batch.create_foreign_key(f"fk_{table}_stored_object", "stored_objects", ["storage_object_id"], ["id"])
            batch.create_unique_constraint(f"uq_{table}_stored_object", ["storage_object_id"])


def downgrade():
    conn = op.get_bind()
    if conn.execute(sa.text("SELECT COUNT(*) FROM stored_objects")).scalar():
        raise RuntimeError("Cannot downgrade while object cleanup records exist")
    for table in ("evidence_assets", "task_evidence"):
        if conn.execute(sa.text(f"SELECT COUNT(*) FROM {table} WHERE data IS NULL")).scalar():
            raise RuntimeError("Cannot downgrade while evidence uses object storage")
    for table in ("evidence_assets", "task_evidence"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"uq_{table}_stored_object", type_="unique")
            batch.drop_constraint(f"fk_{table}_stored_object", type_="foreignkey")
            batch.drop_column("storage_object_id")
            batch.alter_column("data", existing_type=sa.LargeBinary(), nullable=False)
    op.drop_index("ix_stored_objects_state", table_name="stored_objects")
    op.drop_index("ix_stored_objects_owner_id", table_name="stored_objects")
    op.drop_table("stored_objects")
