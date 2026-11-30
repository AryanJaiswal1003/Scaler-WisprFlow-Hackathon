"""Scope replayable case operations to the case they changed.

Before this revision an idempotency key was unique per (actor, operation), so a
key reused on a second case replayed the first case's result and left the
second case unchanged. Keys are now unique per (case, actor, operation).
"""
from alembic import op

revision = "037"
down_revision = "036"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("case_operations") as batch:
        batch.drop_constraint("uq_case_operation_actor_key", type_="unique")
        batch.create_unique_constraint("uq_case_operation_case_actor_key", ["case_id", "actor_id", "operation", "idempotency_key"])


def downgrade():
    # Downgrading fails if the same actor reused a key for one operation on two cases.
    with op.batch_alter_table("case_operations") as batch:
        batch.drop_constraint("uq_case_operation_case_actor_key", type_="unique")
        batch.create_unique_constraint("uq_case_operation_actor_key", ["actor_id", "operation", "idempotency_key"])
