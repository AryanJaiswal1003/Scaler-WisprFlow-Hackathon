"""Record the department task on a work event."""
from alembic import op
import sqlalchemy as sa

revision = "027"
down_revision = "026"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("case_events", sa.Column("subject_id", sa.String(36), nullable=True))
    bind = op.get_bind()
    events = bind.execute(sa.text("SELECT id, case_id, detail FROM case_events WHERE kind = 'task.action'")).mappings().all()
    tasks = bind.execute(sa.text("SELECT id, case_id, action FROM department_tasks")).mappings().all()
    by_case: dict[str, list] = {}
    for task in tasks:
        by_case.setdefault(task["case_id"], []).append(task)
    for event in events:
        matches = [task for task in by_case.get(event["case_id"], []) if event["detail"].startswith(f"{task['action']}:")]
        if not matches:
            continue
        longest = max(len(task["action"]) for task in matches)
        chosen = [task for task in matches if len(task["action"]) == longest]
        if len(chosen) != 1:
            continue
        bind.execute(sa.text("UPDATE case_events SET subject_id = :task_id WHERE id = :event_id"), {"task_id": chosen[0]["id"], "event_id": event["id"]})


def downgrade():
    op.drop_column("case_events", "subject_id")
