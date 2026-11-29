import io

from PIL import Image

from fixture_data import draft_json
from test_api import auth, client, login


def png(color: str) -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (18, 14), color).save(image, "PNG")
    return image.getvalue()


def test_evidence_compare_is_metadata_only_and_permission_scoped(client):
    citizen = auth(client, "compare-citizen@example.com")
    stranger = auth(client, "compare-stranger@example.com")
    admin = login(client, "admin@example.com")
    officer = login(client, "officer@example.com")
    officer_id = client.get("/api/v1/users/me", headers=officer).json()["id"]

    draft = client.post(
        "/api/v1/complaint-drafts",
        headers=citizen,
        json=draft_json(category="streetlight", description="Streetlight pole is damaged", location="Synthetic lane"),
    ).json()
    citizen_evidence = client.post(
        "/api/v1/evidence",
        headers=citizen,
        data={"draft_id": draft["id"], "consent": "true"},
        files={"file": ("before.png", png("red"), "image/png")},
    )
    assert citizen_evidence.status_code == 201, citizen_evidence.text
    before_id = citizen_evidence.json()["id"]
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={citizen_evidence.json()['draft_version']}", headers=citizen).status_code == 200
    case = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "compare-case"}, json={"draft_id": draft["id"]}).json()
    case_id = case["id"]
    task_id = client.get(f"/api/v1/cases/{case_id}", headers=citizen).json()["tasks"][0]["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/assign", headers=admin, json={"officer_id": officer_id}).status_code == 200
    work = client.post(
        f"/api/v1/tasks/{task_id}/evidence",
        headers=officer,
        data={"description": "Work photograph after inspection"},
        files={"file": ("after.png", png("blue"), "image/png")},
    )
    assert work.status_code == 201, work.text
    after_id = work.json()["id"]

    payload = {
        "before": {"source": "citizen_evidence", "id": before_id},
        "after": {"source": "task_evidence", "id": after_id},
    }
    compared = client.post("/api/v1/evidence/compare", headers=citizen, json=payload)
    assert compared.status_code == 200, compared.text
    body = compared.json()
    assert body["same_case"] is True
    assert body["same_file"] is False
    assert body["metadata_only"] is True
    assert body["image_pair"] is True
    assert body["physical_resolution_established"] is False
    assert body["external_submission"] is False
    assert body["before"]["source"] == "citizen_evidence"
    assert body["after"]["source"] == "task_evidence"
    assert body["after"]["task_id"] == task_id
    assert "Work photograph after inspection" not in str(body)
    assert "Physical resolution is not established" in " ".join(body["limitations"])

    officer_view = client.post("/api/v1/evidence/compare", headers=officer, json=payload)
    assert officer_view.status_code == 200
    assert client.post("/api/v1/evidence/compare", headers=stranger, json=payload).status_code == 404
