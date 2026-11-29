"""Initial persistent complaint model."""
from alembic import op
import sqlalchemy as sa

revision = "001"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("users", sa.Column("id", sa.String(36), primary_key=True), sa.Column("email", sa.String(255), nullable=False), sa.Column("password_hash", sa.String(255), nullable=False), sa.Column("role", sa.String(20), nullable=False), sa.Column("token_version", sa.Integer(), nullable=False))
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table("complaint_drafts", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("category", sa.String(64), nullable=False), sa.Column("description", sa.Text(), nullable=False), sa.Column("location", sa.String(500), nullable=False), sa.Column("version", sa.Integer(), nullable=False), sa.Column("confirmed_version", sa.Integer()))
    op.create_index("ix_complaint_drafts_owner_id", "complaint_drafts", ["owner_id"])
    op.create_table("infrastructure_issues", sa.Column("id", sa.String(36), primary_key=True), sa.Column("category", sa.String(64), nullable=False), sa.Column("location", sa.String(500), nullable=False))
    op.create_table("citizen_cases", sa.Column("id", sa.String(36), primary_key=True), sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("draft_id", sa.String(36), sa.ForeignKey("complaint_drafts.id"), nullable=False, unique=True), sa.Column("issue_id", sa.String(36), sa.ForeignKey("infrastructure_issues.id"), nullable=False), sa.Column("idempotency_key", sa.String(128), nullable=False), sa.Column("description", sa.Text(), nullable=False), sa.Column("status", sa.String(50), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint("owner_id", "idempotency_key"))
    op.create_index("ix_citizen_cases_owner_id", "citizen_cases", ["owner_id"])
    op.create_table("department_tasks", sa.Column("id", sa.String(36), primary_key=True), sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False), sa.Column("key", sa.String(64), nullable=False), sa.Column("agency", sa.String(255), nullable=False), sa.Column("action", sa.String(500), nullable=False), sa.Column("depends_on", sa.String(64)), sa.Column("status", sa.String(50), nullable=False))
    op.create_index("ix_department_tasks_case_id", "department_tasks", ["case_id"])
    op.create_table("case_events", sa.Column("id", sa.String(36), primary_key=True), sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False), sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False), sa.Column("kind", sa.String(64), nullable=False), sa.Column("detail", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_case_events_case_id", "case_events", ["case_id"])
    op.create_table("official_responses", sa.Column("id", sa.String(36), primary_key=True), sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False), sa.Column("text", sa.Text(), nullable=False), sa.Column("has_evidence", sa.Boolean(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_official_responses_case_id", "official_responses", ["case_id"])

def downgrade():
    for table in ("official_responses", "case_events", "department_tasks", "citizen_cases", "infrastructure_issues", "complaint_drafts", "users"):
        op.drop_table(table)
