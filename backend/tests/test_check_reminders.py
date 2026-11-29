"""A person who has not answered "Is it fixed?" gets one gentle reminder, not a stream of them."""

from datetime import datetime, timedelta, timezone

from app.db import session
from app.main import app
from app.outbox import CHECK_REMINDER_AFTER, drain_notifications, enqueue_check_reminders
from test_api import auth, client, login  # noqa: F401  (client is a fixture)
from test_cases_overview import new_case


def work_reported_done(client, citizen, key):
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    case_id = new_case(client, citizen, key)
    for task in client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]:
        assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
        assert client.post(f"/api/v1/tasks/{task['id']}/actions", headers=officer, json={"action": "Inspected", "complete": True}).status_code == 200
    response = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Repaired"})
    assert response.status_code == 200
    return case_id, response.json()["assessment"]["version"]


def reminders(client, citizen):
    return [note for note in client.get("/api/v1/notifications", headers=citizen).json() if note["message"].startswith("Reminder:")]


def test_one_reminder_after_three_days_without_an_answer(client):
    citizen = auth(client, "remind-me@example.com")
    waiting, _ = work_reported_done(client, citizen, "remind-waiting")
    answered, version = work_reported_done(client, citizen, "remind-answered")
    assert client.post(f"/api/v1/cases/{answered}/dispute", headers=citizen, json={"comment": "Still broken", "assessment_version": version}).status_code == 200

    db = next(app.dependency_overrides[session]())
    soon = datetime.now(timezone.utc) + CHECK_REMINDER_AFTER - timedelta(hours=1)
    later = datetime.now(timezone.utc) + CHECK_REMINDER_AFTER + timedelta(hours=1)
    assert enqueue_check_reminders(db, now=soon) == 0
    assert enqueue_check_reminders(db, now=later) == 1
    assert enqueue_check_reminders(db, now=later + timedelta(days=5)) == 0
    drain_notifications(db)

    sent = reminders(client, citizen)
    assert len(sent) == 1
    assert sent[0]["case_id"] == waiting
    assert "Please go and look" in sent[0]["message"]
