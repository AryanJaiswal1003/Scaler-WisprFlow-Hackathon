"""Link citizen verification decisions to the reviewed assessment."""
from alembic import op
import sqlalchemy as sa

revision = "022"
down_revision = "021"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("citizen_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("citizen_cases.id"), nullable=False),
        sa.Column("assessment_id", sa.String(36), sa.ForeignKey("resolution_assessments.id"), nullable=False),
        sa.Column("citizen_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_citizen_feedback_case_id", "citizen_feedback", ["case_id"])


def downgrade():
    op.drop_index("ix_citizen_feedback_case_id", table_name="citizen_feedback")
    op.drop_table("citizen_feedback")
