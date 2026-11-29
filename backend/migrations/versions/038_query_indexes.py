"""Indexes for case overview, outbox drain, consent lookup and notification reads."""
from alembic import op

revision = "038"
down_revision = "037"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_citizen_cases_issue_id", "citizen_cases", ["issue_id"]),
    ("ix_outbox_events_published_at", "outbox_events", ["published_at"]),
    ("ix_consent_records_user_purpose_created", "consent_records", ["user_id", "purpose", "created_at"]),
    ("ix_case_events_case_id_kind", "case_events", ["case_id", "kind"]),
    ("ix_notifications_case_id", "notifications", ["case_id"]),
)


def upgrade():
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns)


def downgrade():
    for name, table, _columns in reversed(INDEXES):
        op.drop_index(name, table_name=table)
