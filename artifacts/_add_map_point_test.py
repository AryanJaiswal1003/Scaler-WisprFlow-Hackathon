from pathlib import Path

path = Path(r"d:\Scaler-WisprFlow-Hackathon\backend\tests\test_api.py")
text = path.read_text(encoding="utf-8")
marker = "def test_nearby_candidates_respect_privacy_and_do_not_merge(client):"
test = '''
def test_owner_can_attach_missing_map_point(client):
    owner = auth(client, "map-fix@example.com")
    other = auth(client, "map-other@example.com")
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Deep pothole near the market entrance", "location": "Demo market", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "map-fix"}, json={"draft_id": draft["id"]}).json()["id"]
    detail = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()
    issue_id = detail["issue"]["id"]
    dependency = app.dependency_overrides[session]()
    with next(dependency) as db:
        from app.models import Issue, Draft
        issue = db.get(Issue, issue_id)
        issue.latitude = None
        issue.longitude = None
        issue.location_source = None
        issue.location_uncertainty_m = None
        stored = db.get(Draft, draft["id"])
        stored.latitude = None
        stored.longitude = None
        stored.location_source = None
        stored.location_uncertainty_m = None
        db.commit()
    dependency.close()
    missing = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()
    assert missing["issue"]["latitude"] is None
    denied = client.post(f"/api/v1/cases/{case_id}/map-point", headers=other, json=map_point())
    assert denied.status_code == 404
    attached = client.post(f"/api/v1/cases/{case_id}/map-point", headers=owner, json=map_point())
    assert attached.status_code == 200
    body = attached.json()
    assert body["latitude"] == map_point()["latitude"]
    assert body["longitude"] == map_point()["longitude"]
    assert body["location_source"] == "user_selected"
    again = client.post(f"/api/v1/cases/{case_id}/map-point", headers=owner, json=map_point("beta"))
    assert again.status_code == 409
    restored = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()
    assert restored["issue"]["latitude"] == map_point()["latitude"]
    assert restored["issue"]["longitude"] == map_point()["longitude"]
    timeline = client.get(f"/api/v1/cases/{case_id}/timeline", headers=owner).json()
    assert any(item["kind"] == "issue.map_point_added" for item in timeline)

'''
if "test_owner_can_attach_missing_map_point" in text:
    print("already")
else:
    if marker not in text:
        raise SystemExit("marker missing")
    path.write_text(text.replace(marker, test + marker, 1), encoding="utf-8")
    print("added")
