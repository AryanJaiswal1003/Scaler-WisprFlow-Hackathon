"""Separate case lifecycle, recorded response and citizen verification."""
from alembic import op
import sqlalchemy as sa

revision = "021"
down_revision = "020"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("citizen_cases", sa.Column("lifecycle_status", sa.String(32), nullable=False, server_default="ASSIGNED"))
    op.add_column("citizen_cases", sa.Column("administrative_outcome", sa.String(32), nullable=False, server_default="OPEN"))
    op.add_column("citizen_cases", sa.Column("citizen_verification", sa.String(32), nullable=False, server_default="NOT_REQUESTED"))
    op.execute("""UPDATE citizen_cases SET lifecycle_status = CASE
        WHEN status = 'RESOLVED' THEN 'CLOSED'
        WHEN status = 'CANCELLED' THEN 'CANCELLED'
        WHEN EXISTS (SELECT 1 FROM case_events WHERE case_events.case_id = citizen_cases.id AND case_events.kind = 'task.action') THEN 'IN_PROGRESS'
        ELSE 'ASSIGNED' END""")
    op.execute("""UPDATE citizen_cases SET administrative_outcome = 'RESPONSE_RECORDED'
        WHERE EXISTS (SELECT 1 FROM official_responses WHERE official_responses.case_id = citizen_cases.id)""")
    op.execute("""UPDATE citizen_cases SET citizen_verification = CASE
        WHEN status = 'AWAITING_CITIZEN_VERIFICATION' THEN 'PENDING'
        WHEN status = 'RESOLVED' THEN 'CONFIRMED'
        WHEN status IN ('DISPUTED', 'ESCALATION_DRAFTED') THEN 'DISPUTED'
        ELSE 'NOT_REQUESTED' END""")


def downgrade():
    op.drop_column("citizen_cases", "citizen_verification")
    op.drop_column("citizen_cases", "administrative_outcome")
    op.drop_column("citizen_cases", "lifecycle_status")
