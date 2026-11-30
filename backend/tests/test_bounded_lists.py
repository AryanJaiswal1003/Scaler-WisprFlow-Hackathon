"""BE-13: list endpoints are bounded and deterministically ordered."""
from datetime import datetime, timedelta, timezone
import app.main as main
from app.db import session
from app.main import app
from app.models import Event
from test_api import auth, client, login  # noqa: F401  (client is a fixture)
from test_cases_overview import new_case


def test_timeline_returns_the_most_recent_events_in_order(client, monkeypatch):
    citizen = auth(client, "timeline@example.com")
    case_id = new_case(client, citizen, "timeline-case")
    actor = client.get("/api/v1/users/me", headers=citizen).json()["id"]
    for db in app.dependency_overrides[session]():
        # Ensure these synthetic events are strictly newer than any events emitted
        # by case creation, even on platforms with coarse clock resolution.
        base = datetime.now(timezone.utc) + timedelta(minutes=1)
        for number in range(6):
            db.add(
                Event(
                    case_id=case_id,
                    actor_id=actor,
                    kind="note",
                    detail=f"note {number}",
                    created_at=base + timedelta(seconds=number),
                )
            )
        db.commit()
    monkeypatch.setattr(main, "CASE_HISTORY_LIMIT", 3)
    rows = client.get(f"/api/v1/cases/{case_id}/timeline", headers=citizen).json()
    assert [row["detail"] for row in rows] == ["note 3", "note 4", "note 5"]


def test_officer_task_queue_lists_open_work_first_and_newest_cases_first(client):
    citizen = auth(client, "queue@example.com")
    admin = login(client, "admin@example.com")
    older = new_case(client, citizen, "queue-older")
    newer = new_case(client, citizen, "queue-newer")
    finished = client.get(f"/api/v1/cases/{older}", headers=admin).json()["tasks"]
    officer_id = client.get("/api/v1/officer/directory", headers=admin).json()[0]["id"]
    officer = login(client, "officer@example.com")
    first = next(task for task in finished if not task["depends_on"])
    assert client.post(f"/api/v1/tasks/{first['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{first['id']}/complete", headers=officer, json={"note": "Done"}).status_code == 200
    queue = client.get("/api/v1/officer/tasks", headers=admin).json()
    statuses = [task["status"] for task in queue]
    assert statuses.index("COMPLETED") > max(i for i, s in enumerate(statuses) if s != "COMPLETED")
    open_cases = [task["case_id"] for task in queue if task["status"] != "COMPLETED"]
    assert open_cases.index(newer) < open_cases.index(older)
