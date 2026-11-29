"""Record a person's confirmation that two issues are the same condition."""
from alembic import op
import sqlalchemy as sa

revision = "033"
down_revision = "032"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "issue_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("left_issue_id", sa.String(36), sa.ForeignKey("infrastructure_issues.id"), nullable=False),
        sa.Column("right_issue_id", sa.String(36), sa.ForeignKey("infrastructure_issues.id"), nullable=False),
        sa.Column("confirmed_from_issue_id", sa.String(36), sa.ForeignKey("infrastructure_issues.id"), nullable=False),
        sa.Column("confirmed_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("statement", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("left_issue_id", "right_issue_id", name="uq_issue_link_pair"),
        sa.CheckConstraint("left_issue_id < right_issue_id", name="ck_issue_link_order"),
    )
    op.create_index("ix_issue_links_left_issue_id", "issue_links", ["left_issue_id"])
    op.create_index("ix_issue_links_right_issue_id", "issue_links", ["right_issue_id"])
    op.create_index("ix_issue_links_confirmed_by", "issue_links", ["confirmed_by"])


def downgrade():
    op.drop_index("ix_issue_links_confirmed_by", table_name="issue_links")
    op.drop_index("ix_issue_links_right_issue_id", table_name="issue_links")
    op.drop_index("ix_issue_links_left_issue_id", table_name="issue_links")
    op.drop_table("issue_links")
