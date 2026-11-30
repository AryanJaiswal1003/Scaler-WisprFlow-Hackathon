"""A second photo of the same problem, taken from another angle, finds the earlier report.

Azure AI Vision is replaced by a stand-in that maps each test photo's colour to a
fixed image fingerprint, so the matching rules are tested without a network call.
"""
import io

import pytest
from PIL import Image

from fixture_data import draft_json
from test_api import auth, client

# Fingerprints the stand-in returns per photo colour. Cosine similarity to "green":
# "olive" 0.95 (same pothole, other angle), "red" 0.5 (a different pothole).
FINGERPRINTS = {(0, 128, 0): [1.0, 0.0, 0.0], (128, 128, 0): [0.95, 0.312, 0.0], (255, 0, 0): [0.5, 0.866, 0.0]}


@pytest.fixture
def photo_fingerprints(monkeypatch):
    from app.embeddings import EmbeddingResult
    import app.semantic as semantic

    calls = []

    def fake_embed_image(image: bytes, content_type: str | None):
        colour = Image.open(io.BytesIO(image)).convert("RGB").getpixel((0, 0))
        calls.append(colour)
        return EmbeddingResult(vector=FINGERPRINTS[colour], provider="azure_ai_vision", model="test-vision")

    monkeypatch.setattr(semantic, "embed_image", fake_embed_image)
    return calls


def photo(colour: str) -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (24, 16), colour).save(image, "PNG")
    return image.getvalue()


def citizen(client, email: str, *, image_consent: bool = True) -> dict:
    headers = auth(client, email)
    if image_consent:
        assert client.post("/api/v1/users/me/consents", headers=headers, json={"purpose": "EXTERNAL_IMAGE_PROCESSING", "granted": True, "policy_version": "v1"}).status_code == 201
    return headers


def draft_with_photo(client, headers: dict, colour: str, *, point: str = "alpha", category: str = "pothole", public: bool = True, **coordinates) -> dict:
    payload = draft_json(category=category, description="Deep pothole in the middle of the road", location="Market road", point=point, public_issue=public)
    payload.update(coordinates)
    draft = client.post("/api/v1/complaint-drafts", headers=headers, json=payload).json()
    uploaded = client.post("/api/v1/evidence", headers=headers, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("photo.png", photo(colour), "image/png")})
    assert uploaded.status_code == 201, uploaded.text
    return client.get(f"/api/v1/complaint-drafts/{draft['id']}", headers=headers).json()


def submit(client, headers: dict, draft: dict, key: str, **extra) -> tuple[int, dict]:
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={draft['version']}", headers=headers).status_code == 200
    response = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft["id"], **extra})
    return response.status_code, response.json()


def reported(client, headers: dict, colour: str, key: str, *, public: bool = True) -> str:
    """A citizen reports a pothole at point alpha with a photo; returns the issue id."""
    draft = draft_with_photo(client, headers, colour, public=public)
    # The review screen checks for earlier reports, which stores this photo's fingerprint.
    assert client.get(f"/api/v1/complaint-drafts/{draft['id']}/related-issues", headers=headers).status_code == 200
    status, case = submit(client, headers, draft, key)
    assert status == 201
    return client.get(f"/api/v1/cases/{case['id']}", headers=headers).json()["issue"]["id"]


def likely_same(client, headers: dict, draft: dict):
    response = client.get(f"/api/v1/complaint-drafts/{draft['id']}/related-issues", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["likely_same"]


def test_another_angle_of_the_same_pothole_finds_the_earlier_report(client, photo_fingerprints):
    first = citizen(client, "same-first@example.com")
    issue_id = reported(client, first, "green", "same-first")

    second = citizen(client, "same-second@example.com")
    match = likely_same(client, second, draft_with_photo(client, second, "olive", point="beta"))
    assert match is not None
    assert match["issue_id"] == issue_id
    assert match["match"] == "photo"
    assert match["category"] == "pothole"
    assert match["yours"] is False
    assert "reported_at" in match
    # Someone else's report: no place, distance or photo is revealed.
    assert not {"location", "latitude", "longitude", "distance_band_m", "evidence_ids"} & set(match)


def test_a_different_pothole_nearby_is_not_offered(client, photo_fingerprints):
    first = citizen(client, "different-first@example.com")
    reported(client, first, "green", "different-first")
    second = citizen(client, "different-second@example.com")
    assert likely_same(client, second, draft_with_photo(client, second, "red", point="beta")) is None


def test_a_matching_photo_far_away_is_not_offered(client, photo_fingerprints):
    first = citizen(client, "far-first@example.com")
    reported(client, first, "green", "far-first")
    second = citizen(client, "far-second@example.com")
    far = draft_with_photo(client, second, "olive", latitude=12.9766, longitude=77.5946)  # about 550 m north
    assert likely_same(client, second, far) is None


def test_another_kind_of_problem_is_not_offered(client, photo_fingerprints):
    first = citizen(client, "kind-first@example.com")
    reported(client, first, "green", "kind-first")
    second = citizen(client, "kind-second@example.com")
    assert likely_same(client, second, draft_with_photo(client, second, "olive", point="beta", category="garbage")) is None


def test_private_reports_and_missing_consent_are_respected(client, photo_fingerprints):
    first = citizen(client, "private-first@example.com")
    reported(client, first, "green", "private-first", public=False)
    second = citizen(client, "private-second@example.com")
    assert likely_same(client, second, draft_with_photo(client, second, "olive", point="beta")) is None

    public_first = citizen(client, "consent-first@example.com")
    reported(client, public_first, "green", "consent-first")
    calls_before = len(photo_fingerprints)
    no_consent = citizen(client, "consent-second@example.com", image_consent=False)
    assert likely_same(client, no_consent, draft_with_photo(client, no_consent, "olive", point="beta")) is None
    # Without consent the second photo is never sent for a fingerprint.
    assert len(photo_fingerprints) == calls_before


def test_your_own_earlier_report_is_offered_too(client, photo_fingerprints):
    owner = citizen(client, "own-repeat@example.com")
    issue_id = reported(client, owner, "green", "own-repeat-first", public=False)
    match = likely_same(client, owner, draft_with_photo(client, owner, "olive", point="beta", public=False))
    assert match["issue_id"] == issue_id and match["yours"] is True


def test_saying_it_is_the_same_links_the_new_complaint_to_the_earlier_one(client, photo_fingerprints):
    first = citizen(client, "link-first@example.com")
    issue_id = reported(client, first, "green", "link-first")
    second = citizen(client, "link-second@example.com")
    draft = draft_with_photo(client, second, "olive", point="beta")
    status, case = submit(client, second, draft, "link-second", same_as_issue_id=issue_id)
    assert status == 201, case
    detail = client.get(f"/api/v1/cases/{case['id']}", headers=second).json()
    recurrence = client.get(f"/api/v1/issues/{detail['issue']['id']}/recurrence", headers=second).json()
    assert [link["other_issue_id"] for link in recurrence["confirmed_links"]] == [issue_id]
    assert recurrence["merged"] is False
    kinds = [event["kind"] for event in client.get(f"/api/v1/cases/{case['id']}/timeline", headers=second).json()]
    assert "issue.linked" in kinds


def test_a_report_you_cannot_see_cannot_be_named_as_the_same(client, photo_fingerprints):
    first = citizen(client, "hidden-first@example.com")
    hidden_issue = reported(client, first, "green", "hidden-first", public=False)
    second = citizen(client, "hidden-second@example.com")
    draft = draft_with_photo(client, second, "olive", point="beta")
    status, _ = submit(client, second, draft, "hidden-second", same_as_issue_id=hidden_issue)
    assert status == 404
    # Nothing was created: the same draft can still be sent without the link.
    status, _ = submit(client, second, client.get(f"/api/v1/complaint-drafts/{draft['id']}", headers=second).json(), "hidden-second-retry")
    assert status == 201
