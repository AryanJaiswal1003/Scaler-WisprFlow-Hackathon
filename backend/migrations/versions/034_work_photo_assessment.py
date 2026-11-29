"""Remember which resolution snapshot was current when a work photo was stored."""
from alembic import op
import sqlalchemy as sa

revision = "034"
down_revision = "033"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("task_evidence") as batch:
        batch.add_column(sa.Column("resolution_assessment_id", sa.String(36), nullable=True))
        batch.create_foreign_key("fk_task_evidence_resolution_assessment", "resolution_assessments", ["resolution_assessment_id"], ["id"])


def downgrade():
    with op.batch_alter_table("task_evidence") as batch:
        batch.drop_constraint("fk_task_evidence_resolution_assessment", type_="foreignkey")
        batch.drop_column("resolution_assessment_id")
