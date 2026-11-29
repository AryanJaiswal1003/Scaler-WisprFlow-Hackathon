import io

from PIL import Image
from test_api import auth, client
from app.db import session
from app.main import app
from app.models import Case, OutboxEvent
from fixture_data import draft_json


def test_other_user_cannot_submit_someone_elses_confirmed_draft(client):
    owner = auth(client, "boundary-owner@example.com")
    other = auth(client, "boundary-other@example.com")
    draft = client.post(
        "/api/v1/complaint-drafts",
        headers=owner,
        json=draft_json(category="pothole", description="Large pothole with suspected water leak", location="Boundary street"),
    ).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200

    stolen = client.post("/api/v1/cases", headers={**other, "Idempotency-Key": "stolen-draft"}, json={"draft_id": draft["id"]})
    assert stolen.status_code == 404

    dependency = app.dependency_overrides[session]()
    try:
        db = next(dependency)
        assert db.query(Case).filter_by(draft_id=draft["id"]).count() == 0
        assert db.query(OutboxEvent).filter_by(event_type="case.created").count() == 0
    finally:
        dependency.close()

    created = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "owner-submit"}, json={"draft_id": draft["id"]})
    assert created.status_code == 201


def test_draft_mutation_after_confirmation_blocks_case_submission_until_reapproved(client):
    owner = auth(client, "boundary-stale-confirmation@example.com")
    draft = client.post(
        "/api/v1/complaint-drafts",
        headers=owner,
        json=draft_json(category="pothole", description="Large pothole with suspected water leak", location="Boundary lane"),
    ).json()
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=owner).status_code == 200

    image = io.BytesIO()
    Image.new("RGB", (24, 24), "gray").save(image, "PNG")
    uploaded = client.post(
        "/api/v1/evidence",
        headers=owner,
        data={"draft_id": draft["id"], "consent": "true"},
        files={"file": ("boundary.png", image.getvalue(), "image/png")},
    )
    assert uploaded.status_code == 201
    assert uploaded.json()["draft_version"] > 1

    stale = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "stale-confirmation"}, json={"draft_id": draft["id"]})
    assert stale.status_code == 409
    assert "requires confirmation" in stale.json()["detail"]

    current_version = uploaded.json()["draft_version"]
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={current_version}", headers=owner).status_code == 200
    created = client.post("/api/v1/cases", headers={**owner, "Idempotency-Key": "fresh-confirmation"}, json={"draft_id": draft["id"]})
    assert created.status_code == 201
