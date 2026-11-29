from test_api import auth, client, login
from app.db import session
from app.main import app
from app.outbox import drain_notifications


def drain():
    dependency = app.dependency_overrides[session]()
    db = next(dependency)
    try:
        return drain_notifications(db)
    finally:
        dependency.close()


def submit(client, headers, payload, key):
    draft = client.post("/api/v1/complaint-drafts", headers=headers, json=payload).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=headers).status_code == 200
    created = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft["id"]})
    assert created.status_code == 201
    case = client.get(f"/api/v1/cases/{created.json()['id']}", headers=headers).json()
    return case


def test_confirmed_link_does_not_merge_or_reveal_a_private_report(client):
    owner = auth(client, "link-owner@example.com")
    viewer = auth(client, "link-viewer@example.com")
    stranger = auth(client, "link-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    other_officer = login(client, "other-officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    private_text = "Private street address"
    statement = "This is the same damaged stretch I reported"
    base = {"category": "pothole", "description": "Deep pothole in the road", "location": private_text, "latitude": 12.9716, "longitude": 77.5946, "location_source": "user_selected", "location_uncertainty_m": 20}
    private_case = submit(client, owner, {**base, "public_issue": False}, "private")
    public_case = submit(client, owner, {**base, "public_issue": True, "description": "Public road damage"}, "public")
    viewer_case = submit(client, viewer, {**base, "description": "Viewer road damage", "latitude": 12.972, "public_issue": False}, "viewer")
    private_issue = private_case["issue"]["id"]
    public_issue = public_case["issue"]["id"]
    viewer_issue = viewer_case["issue"]["id"]
    assert client.get(f"/api/v1/issues/{private_issue}", headers=viewer).status_code == 404
    public_view = client.get(f"/api/v1/issues/{public_issue}", headers=viewer).json()
    assert public_view["location"] is None and public_view["location_precision"] == "coarse_grid"
    assert public_view["latitude"] == 12.97 and public_view["case_id"] is None and private_text not in str(public_view)
    nearby = client.get("/api/v1/issues/nearby", headers=viewer, params={"latitude": 12.972, "longitude": 77.5946, "radius_m": 1500})
    assert nearby.status_code == 200
    found = [item["issue_id"] for item in nearby.json()["candidates"]]
    assert public_issue in found and private_issue not in found
    assert all(item["relationship"] == "nearby_candidate" for item in nearby.json()["candidates"])
    assert private_text not in nearby.text
    assert client.get(f"/api/v1/issues/{public_issue}/history", headers=viewer).status_code == 404
    assert client.get(f"/api/v1/issues/{viewer_issue}/recurrence", headers=viewer).json()["confirmed_links"] == []
    hidden = client.post(f"/api/v1/issues/{viewer_issue}/links", headers=viewer, json={"target_issue_id": private_issue, "statement": statement})
    assert hidden.status_code == 404
    blank = client.post(f"/api/v1/issues/{viewer_issue}/links", headers=viewer, json={"target_issue_id": public_issue, "statement": "   "})
    assert blank.status_code == 422
    itself = client.post(f"/api/v1/issues/{viewer_issue}/links", headers=viewer, json={"target_issue_id": viewer_issue, "statement": statement})
    assert itself.status_code == 422
    linked = client.post(f"/api/v1/issues/{viewer_issue}/links", headers=viewer, json={"target_issue_id": public_issue, "statement": statement})
    assert linked.status_code == 201 and linked.json()["merged"] is False and linked.json()["sent"] is False
    assert client.post(f"/api/v1/issues/{viewer_issue}/links", headers=viewer, json={"target_issue_id": public_issue, "statement": "again"}).status_code == 409
    assert client.post(f"/api/v1/issues/{public_issue}/links", headers=owner, json={"target_issue_id": viewer_issue, "statement": "again"}).status_code == 404
    recurrence = client.get(f"/api/v1/issues/{viewer_issue}/recurrence", headers=viewer).json()
    assert recurrence["merged"] is False and recurrence["confirmed_links"][0]["other_issue_id"] == public_issue
    assert recurrence["confirmed_links"][0]["statement"] == statement
    owner_view = client.get(f"/api/v1/issues/{public_issue}/recurrence", headers=owner).json()["confirmed_links"][0]
    assert owner_view["other_issue_id"] is None and owner_view["statement"] is None and owner_view["merged"] is False
    stranger_view = client.get(f"/api/v1/issues/{public_issue}/recurrence", headers=stranger).json()["confirmed_links"]
    assert stranger_view == []
    history = client.get(f"/api/v1/issues/{viewer_issue}/history", headers=viewer).json()
    assert any(item["kind"] == "issue.linked" and "were not merged" in item["detail"] and statement not in item["detail"] for item in history["events"])
    assert client.get(f"/api/v1/cases/{viewer_case['id']}", headers=viewer).json()["id"] != public_case["id"]
    assert client.get(f"/api/v1/issues/{private_issue}", headers=owner).json()["latitude"] == 12.9716
    assert client.get(f"/api/v1/issues/{public_issue}", headers=owner).json()["latitude"] == 12.9716
    assert drain() >= 1
    notes = client.get("/api/v1/notifications", headers=owner).json()
    assert any("were not merged" in item["message"] and "nothing was sent to an authority" in item["message"] and statement not in item["message"] and private_text not in item["message"] for item in notes)
    task_id = public_case["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    exact = client.get(f"/api/v1/issues/{public_issue}", headers=officer).json()
    assert exact["location"] == private_text and exact["case_id"] == public_case["id"]
    assert client.get(f"/api/v1/issues/{private_issue}", headers=other_officer).status_code == 404
    owner_export = client.get("/api/v1/users/me/data-export/issue_links", headers=owner).json()["items"]
    assert owner_export and owner_export[0]["statement"] is None and viewer_issue not in str(owner_export)
    viewer_export = client.get("/api/v1/users/me/data-export/issue_links", headers=viewer).json()["items"]
    assert viewer_export[0]["statement"] == statement and public_issue in str(viewer_export)
    assert private_text not in client.get("/api/v1/users/me/data-export/issue_links", headers=viewer).text
