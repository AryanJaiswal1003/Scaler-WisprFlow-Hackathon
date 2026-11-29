from fixture_data import draft_json
from test_api import auth, client, login


def submit_case(client, headers, key, payload):
    draft = client.post("/api/v1/complaint-drafts", headers=headers, json=payload).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=headers).status_code == 200
    created = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft["id"]})
    assert created.status_code == 201, created.text
    return client.get(f"/api/v1/cases/{created.json()['id']}", headers=headers).json()


def by_value(items):
    return {item["value"]: item["count"] for item in items}


def test_analytics_are_scoped_to_readable_stored_rows(client):
    owner = auth(client, "analytics-owner@example.com")
    other = auth(client, "analytics-other@example.com")
    stranger = auth(client, "analytics-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]

    owner_case = submit_case(
        client,
        owner,
        "owner-case",
        draft_json(
            category="pothole",
            description="Owner private pothole with a suspected water pipeline leak",
            location="Owner private location",
            public_issue=True,
        ),
    )
    other_case = submit_case(
        client,
        other,
        "other-case",
        draft_json(
            category="garbage",
            description="Other private garbage dumped near a wall",
            location="Other private location",
            point="beta",
        ),
    )

    assert client.post(f"/api/v1/tasks/{owner_case['tasks'][0]['id']}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    linked = client.post(
        f"/api/v1/issues/{other_case['issue']['id']}/links",
        headers=other,
        json={"target_issue_id": owner_case["issue"]["id"], "statement": "Same stretch of road"},
    )
    assert linked.status_code == 201, linked.text

    owner_overview = client.get("/api/v1/analytics/overview", headers=owner).json()
    assert owner_overview["scope"] == {"role": "citizen", "visibility": "owned_cases", "case_count": 1}
    assert owner_overview["counts"]["cases"] == 1
    assert owner_overview["counts"]["confirmed_issue_links"] == 0

    owner_categories = by_value(client.get("/api/v1/analytics/categories", headers=owner).json()["categories"])
    assert owner_categories == {"pothole": 1}
    assert "Other private location" not in client.get("/api/v1/analytics/categories", headers=owner).text

    admin_categories = by_value(client.get("/api/v1/analytics/categories", headers=admin).json()["categories"])
    assert admin_categories == {"garbage": 1, "pothole": 1}

    officer_overview = client.get("/api/v1/analytics/overview", headers=officer).json()
    assert officer_overview["scope"]["visibility"] == "assigned_cases"
    assert officer_overview["counts"]["cases"] == 1
    assert by_value(client.get("/api/v1/analytics/categories", headers=officer).json()["categories"]) == {"pothole": 1}

    stranger_overview = client.get("/api/v1/analytics/overview", headers=stranger).json()
    assert stranger_overview["counts"]["cases"] == 0
    assert client.get("/api/v1/analytics/categories", headers=stranger).json()["categories"] == []

    dependencies = client.get("/api/v1/analytics/dependencies", headers=owner).json()
    statuses = by_value(dependencies["tasks_by_status"])
    assert statuses["READY"] == 1 and statuses["BLOCKED_BY_DEPENDENCY"] == 1
    assert dependencies["dependency_edges"] == 1
    assert dependencies["blocked_tasks"] == 1
    assert dependencies["routing_mode"] == "source_backed_rules"
    assert dependencies["simulated"] is False and dependencies["jurisdiction_verified"] is False

    recurrence = client.get("/api/v1/analytics/recurrence", headers=other).json()
    assert recurrence["inferred_recurrence"] is False and recurrence["merged"] is False
    assert by_value(recurrence["confirmed_links"]) == {"garbage": 1}

    neglect = client.get("/api/v1/analytics/neglect", headers=admin).json()
    assert neglect["score_available"] is False and neglect["score"] is None
    assert neglect["stored_indicators"]["open_cases"] == 2
    assert "Owner private pothole" not in str(neglect)
