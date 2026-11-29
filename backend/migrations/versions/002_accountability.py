"""Officer assignments, assessments, and escalation drafts."""
from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("department_tasks") as batch:
        batch.add_column(sa.Column("assigned_to", sa.String(36), nullable=True))
        batch.create_foreign_key("fk_tasks_assigned_to_users", "users", ["assigned_to"], ["id"])
        batch.create_index("ix_department_tasks_assigned_to", ["assigned_to"])
    op.create_table("resolution_assessments", sa.Column("id", sa.String(36), primary_key=True), sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False), sa.Column("response_id", sa.String(36), sa.ForeignKey("official_responses.id"), nullable=False), sa.Column("outcome", sa.String(64), nullable=False), sa.Column("explanation", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_resolution_assessments_case_id", "resolution_assessments", ["case_id"])
    op.create_table("escalation_dossiers", sa.Column("id", sa.String(36), primary_key=True), sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("content", sa.Text(), nullable=False), sa.Column("approved", sa.Boolean(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_escalation_dossiers_case_id", "escalation_dossiers", ["case_id"])

def downgrade():
    op.drop_table("escalation_dossiers")
    op.drop_table("resolution_assessments")
    with op.batch_alter_table("department_tasks") as batch:
        batch.drop_index("ix_department_tasks_assigned_to")
        batch.drop_constraint("fk_tasks_assigned_to_users", type_="foreignkey")
        batch.drop_column("assigned_to")
