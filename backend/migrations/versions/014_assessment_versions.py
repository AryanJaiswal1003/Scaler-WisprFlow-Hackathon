"""Version resolution snapshots without deleting prior assessments."""
from alembic import op
import sqlalchemy as sa
revision = "014"
down_revision = "013"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("resolution_assessments") as batch:
        batch.add_column(sa.Column("version", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("source_hash", sa.String(64), nullable=True))
        batch.add_column(sa.Column("rules_version", sa.String(32), nullable=False, server_default="legacy"))
    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id, case_id FROM resolution_assessments ORDER BY case_id, created_at, id")).all()
    versions = {}
    for row in rows:
        versions[row.case_id] = versions.get(row.case_id, 0) + 1
        connection.execute(sa.text("UPDATE resolution_assessments SET version = :version WHERE id = :id"), {"version": versions[row.case_id], "id": row.id})
    with op.batch_alter_table("resolution_assessments") as batch:
        batch.alter_column("version", existing_type=sa.Integer(), nullable=False)
        batch.create_unique_constraint("uq_resolution_case_version", ["case_id", "version"])

def downgrade():
    with op.batch_alter_table("resolution_assessments") as batch:
        batch.drop_constraint("uq_resolution_case_version", type_="unique")
        batch.drop_column("rules_version")
        batch.drop_column("source_hash")
        batch.drop_column("version")
