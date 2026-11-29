import io
from PIL import Image
from test_api import auth, client, login
from fixture_data import draft_json, map_point


def png() -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (16, 12), "blue").save(image, "PNG")
    return image.getvalue()


def test_work_photo_keeps_the_snapshot_current_at_upload(client):
    citizen = auth(client, "photo-citizen@example.com")
    stranger = auth(client, "photo-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]
    draft = client.post("/api/v1/complaint-drafts", headers=citizen, json={"category": "pothole", "description": "Damaged road surface", "location": "Test ward", **map_point()}).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=citizen).status_code == 200
    case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "photo-case"}, json={"draft_id": draft["id"]}).json()["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200

    def upload(name: str):
        return client.post(f"/api/v1/tasks/{task_id}/evidence", headers=officer, data={"description": name}, files={"file": ("photo.png", png(), "image/png")})

    early = upload("Before any response")
    assert early.status_code == 201
    assert early.json()["resolution_assessment_id"] is None and early.json()["resolution_version"] is None
    assert client.post(f"/api/v1/cases/{case_id}/official-responses", headers=officer, json={"text": "Recorded for the file"}).status_code == 200
    first = upload("After the response")
    second = upload("A later photograph")
    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["resolution_version"] + 1 == second.json()["resolution_version"]
    stored_first = client.get(f"/api/v1/task-evidence/{first.json()['id']}", headers=citizen).json()
    stored_second = client.get(f"/api/v1/task-evidence/{second.json()['id']}", headers=citizen).json()
    stored_early = client.get(f"/api/v1/task-evidence/{early.json()['id']}", headers=citizen).json()
    assert stored_early["resolution_assessment_id"] is None
    assert stored_first["resolution_assessment_id"] == first.json()["resolution_assessment_id"]
    assert stored_first["resolution_version"] != stored_second["resolution_version"]
    history = client.get(f"/api/v1/cases/{case_id}/resolution/history", headers=citizen).json()
    by_version = {item["version"]: item for item in history}
    assert stored_first["id"] in by_version[stored_first["resolution_version"]]["checks"]["work_evidence_ids"]
    assert stored_second["id"] not in by_version[stored_first["resolution_version"]]["checks"]["work_evidence_ids"]
    assert stored_second["id"] in by_version[stored_second["resolution_version"]]["checks"]["work_evidence_ids"]
    assert by_version[stored_second["resolution_version"]]["checks"]["physical_resolution_established"] is False
    assert client.get(f"/api/v1/task-evidence/{first.json()['id']}", headers=stranger).status_code == 404
    exported = client.get("/api/v1/users/me/data-export/task_evidence", headers=citizen).json()["items"]
    match = next(item for item in exported if item["id"] == first.json()["id"])
    assert match["resolution_assessment_id"] == stored_first["resolution_assessment_id"]
