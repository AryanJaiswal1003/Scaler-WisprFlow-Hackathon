"""GET /api/v1/cases/overview: one set-based call for the citizen home page."""

import json
import re
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.engine import Engine

from fixture_data import map_point
from test_api import auth, client, login  # noqa: F401  (client is a fixture)

KEYS = {"id", "description", "category", "location", "status", "created_at", "updated_at", "latitude", "longitude", "dimensions", "open_tasks", "agencies", "latest_decision", "next_step"}
NEXT_STEPS = {"WAITING_FOR_OFFICER", "WORK_IN_PROGRESS", "CHECK_THE_WORK", "RESOLVED", "ESCALATED", "CLOSED"}


def new_case(client, headers, key, category="pothole", description="Pothole and leaking water pipeline"):
    draft = client.post("/api/v1/complaint-drafts", headers=headers, json={"category": category, "description": description, "location": f"Ward {key}", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=headers).status_code == 200
    created = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft["id"]})
    assert created.status_code == 201
    return created.json()["id"]


@contextmanager
def count_queries():
    statements: list[str] = []
    def before(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)
    event.listen(Engine, "before_cursor_execute", before)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", before)


def test_overview_shape_scoping_and_next_steps(client):
    citizen = auth(client, "overview-citizen@example.com")
    stranger = auth(client, "overview-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    waiting = new_case(client, citizen, "waiting")
    working = new_case(client, citizen, "working")
    checking = new_case(client, citizen, "checking", category="streetlight", description="Streetlight dark for weeks")
    disputed = new_case(client, citizen, "disputed", category="streetlight", description="Streetlight still dark here")
    cancelled = new_case(client, citizen, "cancelled")
    stranger_case = new_case(client, stranger, "stranger")

    working_tasks = client.get(f"/api/v1/cases/{working}", headers=citizen).json()["tasks"]
    assert client.post(f"/api/v1/tasks/{working_tasks[0]['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    assert client.post(f"/api/v1/tasks/{working_tasks[0]['id']}/acknowledge", headers=officer).status_code == 200
    versions = {}
    for case_id in (checking, disputed):
        for task in client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"]:
            assert client.post(f"/api/v1/tasks/{task['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
            assert client.post(f"/api/v1/tasks/{task['id']}/actions", headers=officer, json={"action": "Inspected", "complete": True}).status_code == 200
        versions[case_id] = client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Repaired"}).json()["assessment"]["version"]
    assert client.post(f"/api/v1/cases/{disputed}/dispute", headers=citizen, json={"comment": "Still dark at night", "assessment_version": versions[disputed]}).status_code == 200
    assert client.post(f"/api/v1/cases/{cancelled}/cancellation", headers=citizen, json={"reason": "Raised by mistake"}).status_code == 200

    response = client.get("/api/v1/cases/overview", headers=citizen)
    assert response.status_code == 200
    rows = response.json()
    assert [row["id"] for row in rows] == [cancelled, disputed, checking, working, waiting]
    assert all(set(row) == KEYS for row in rows)
    by_id = {row["id"]: row for row in rows}
    assert by_id[waiting]["next_step"] == "WAITING_FOR_OFFICER"
    assert by_id[working]["next_step"] == "WORK_IN_PROGRESS"
    assert by_id[checking]["next_step"] == "CHECK_THE_WORK"
    assert by_id[disputed]["next_step"] == "ESCALATED"
    assert by_id[cancelled]["next_step"] == "CLOSED"
    assert all(row["next_step"] in NEXT_STEPS for row in rows)
    assert by_id[disputed]["latest_decision"]["decision"] == "DISPUTED"
    assert by_id[disputed]["latest_decision"]["comment"] == "Still dark at night"
    assert by_id[disputed]["latest_decision"]["assessment_version"] == versions[disputed]
    assert by_id[waiting]["latest_decision"] is None
    assert by_id[cancelled]["open_tasks"] == []
    assert len(by_id[waiting]["open_tasks"]) == 2
    assert set(by_id[waiting]["open_tasks"][0]) == {"id", "key", "action", "agency", "status", "depends_on"}
    assert by_id[waiting]["agencies"] and all(isinstance(name, str) for name in by_id[waiting]["agencies"])
    assert len(by_id[waiting]["agencies"]) == len(set(by_id[waiting]["agencies"]))
    assert by_id[waiting]["category"] == "pothole" and by_id[waiting]["location"] == "Ward waiting"
    assert re.search(r"\+00:00$", by_id[waiting]["created_at"]) and re.search(r"\+00:00$", by_id[waiting]["updated_at"])
    assert by_id[disputed]["updated_at"] >= by_id[disputed]["created_at"]
    # Dimensions are identical to case detail.
    for case_id in by_id:
        assert by_id[case_id]["dimensions"] == client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["dimensions"]
    assert stranger_case not in by_id

    assert [row["id"] for row in client.get("/api/v1/cases/overview?limit=2", headers=citizen).json()] == [cancelled, disputed]
    assert client.get("/api/v1/cases/overview?limit=0", headers=citizen).status_code == 422
    assert client.get("/api/v1/cases/overview?limit=101", headers=citizen).status_code == 422
    assert client.get("/api/v1/cases/overview").status_code in (401, 403)
    assert [row["id"] for row in client.get("/api/v1/cases/overview", headers=stranger).json()] == [stranger_case]
    assert {row["id"] for row in client.get("/api/v1/cases/overview", headers=officer).json()} == {working, checking, disputed}
    assert {row["id"] for row in client.get("/api/v1/cases/overview", headers=admin).json()} == {waiting, working, checking, disputed, cancelled, stranger_case}

    example = by_id[disputed]
    print("OVERVIEW_EXAMPLE " + json.dumps(example, ensure_ascii=False, sort_keys=True))


def test_overview_query_count_does_not_grow_with_cases(client):
    citizen = auth(client, "overview-count@example.com")
    new_case(client, citizen, "count-1")
    with count_queries() as one:
        assert len(client.get("/api/v1/cases/overview", headers=citizen).json()) == 1
    for index in range(2, 9):
        new_case(client, citizen, f"count-{index}")
    with count_queries() as many:
        assert len(client.get("/api/v1/cases/overview", headers=citizen).json()) == 8
    print(f"OVERVIEW_QUERIES one={len(one)} many={len(many)}")
    assert len(many) == len(one)
    assert len(many) <= 15
