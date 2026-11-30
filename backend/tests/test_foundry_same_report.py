"""Same-problem check with Azure AI Foundry: a vision model describes each photo,
and a text model decides whether the new report matches an earlier one nearby.

Both models are replaced by stand-ins here; the provider tests pin the exact
requests sent to the Foundry chat-completions endpoint.
"""
import base64
import io
import json

import pytest
from PIL import Image

from fixture_data import draft_json
from test_api import auth, client

FOUNDRY = {"FOUNDRY_CHAT_ENDPOINT": "https://foundry.example/openai/v1", "FOUNDRY_CHAT_API_KEY": "test-foundry-key", "FOUNDRY_CHAT_MODEL": "judge-model", "FOUNDRY_VISION_MODEL": "vision-model"}
CONSENTS = ("EXTERNAL_IMAGE_PROCESSING", "EXTERNAL_LANGUAGE_MODEL_PROCESSING")
# What the stand-in vision model "sees" in each test photo, by colour.
SCENES = {
    (0, 128, 0): "Large pothole with water beside a yellow bus shelter and a red post box.",
    (128, 128, 0): "Wide water-filled hole in the road in front of a yellow bus shelter; red post box nearby.",
    (255, 0, 0): "Small round pothole in a concrete lane between houses with blue doors.",
}


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx
            raise httpx.HTTPStatusError("failed", request=None, response=None)

    def json(self):
        return self.payload


def chat_reply(text: str) -> FakeResponse:
    return FakeResponse({"choices": [{"message": {"role": "assistant", "content": text}}]})


def photo(colour: str) -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (24, 16), colour).save(image, "PNG")
    return image.getvalue()


@pytest.fixture
def foundry(monkeypatch):
    """Configure Foundry and replace both models. `judge` holds what the text model was shown."""
    import app.semantic as semantic

    for name, value in FOUNDRY.items():
        monkeypatch.setenv(name, value)
    state = {"described": [], "judged": [], "verdict": None}

    def fake_describe(image: bytes, media_type: str | None) -> str:
        colour = Image.open(io.BytesIO(image)).convert("RGB").getpixel((0, 0))
        state["described"].append(colour)
        return SCENES[colour]

    def fake_pick(new: dict, earlier: list[dict]):
        state["judged"].append({"new": new, "earlier": earlier})
        verdict = state["verdict"]
        return verdict(new, earlier) if callable(verdict) else (None, 0.0)

    monkeypatch.setattr(semantic, "describe_photo", fake_describe)
    monkeypatch.setattr(semantic, "pick_same", fake_pick)
    return state


def same_scene(new: dict, earlier: list[dict]):
    """Stand-in judgement: the earlier report whose photo mentions the yellow bus shelter."""
    for item in earlier:
        if any("yellow bus shelter" in text for text in item.get("photos", [])):
            return item["n"], 0.9
    return None, 0.2


def citizen(client, email: str, consents=CONSENTS) -> dict:
    headers = auth(client, email)
    for purpose in consents:
        assert client.post("/api/v1/users/me/consents", headers=headers, json={"purpose": purpose, "granted": True, "policy_version": "v1"}).status_code == 201
    return headers


def draft_with_photo(client, headers, colour, *, point="alpha", public=True, description="Deep pothole in the middle of the road", **coordinates) -> dict:
    payload = draft_json(category="pothole", description=description, location="Market road", point=point, public_issue=public)
    payload.update(coordinates)
    draft = client.post("/api/v1/complaint-drafts", headers=headers, json=payload).json()
    if colour:
        uploaded = client.post("/api/v1/evidence", headers=headers, data={"draft_id": draft["id"], "consent": "true"}, files={"file": ("photo.png", photo(colour), "image/png")})
        assert uploaded.status_code == 201, uploaded.text
    return client.get(f"/api/v1/complaint-drafts/{draft['id']}", headers=headers).json()


def related(client, headers, draft) -> dict:
    response = client.get(f"/api/v1/complaint-drafts/{draft['id']}/related-issues", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def reported(client, headers, colour, key, *, public=True, description="Deep pothole in the middle of the road") -> str:
    draft = draft_with_photo(client, headers, colour, public=public, description=description)
    related(client, headers, draft)  # the review screen check stores this photo's description
    assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version={draft['version']}", headers=headers).status_code == 200
    created = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft["id"]})
    assert created.status_code == 201, created.text
    return client.get(f"/api/v1/cases/{created.json()['id']}", headers=headers).json()["issue"]["id"]


# --- provider requests -------------------------------------------------------------------------

def test_describe_photo_sends_the_image_to_the_vision_model(monkeypatch):
    import app.foundry as foundry

    for name, value in FOUNDRY.items():
        monkeypatch.setenv(name, value)
    calls = []

    def fake_post(url, *, headers, json, timeout):
        calls.append({"url": url, "headers": headers, "json": json})
        return chat_reply("  Pothole next to a yellow bus shelter.  ")

    monkeypatch.setattr(foundry.httpx, "post", fake_post)
    assert foundry.describe_photo(b"\x89PNG-bytes", "image/png") == "Pothole next to a yellow bus shelter."
    call = calls[0]
    assert call["url"] == "https://foundry.example/openai/v1/chat/completions"
    assert call["headers"]["api-key"] == "test-foundry-key"
    assert call["json"]["model"] == "vision-model"
    image_part = next(part for part in call["json"]["messages"][-1]["content"] if part["type"] == "image_url")
    assert image_part["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(b"\x89PNG-bytes").decode()
    # The description must not carry people or identifying details.
    instructions = json.dumps(call["json"]["messages"])
    assert "faces" in instructions and "number plates" in instructions


def test_pick_same_asks_the_text_model_for_json_and_reads_it(monkeypatch):
    import app.foundry as foundry

    for name, value in FOUNDRY.items():
        monkeypatch.setenv(name, value)
    calls = []
    replies = iter(['{"same_as": 2, "confidence": 0.93}', '{"same_as": null, "confidence": 0.1}', "not json", '{"same_as": 7, "confidence": 0.9}'])

    def fake_post(url, *, headers, json, timeout):
        calls.append(json)
        return chat_reply(next(replies))

    monkeypatch.setattr(foundry.httpx, "post", fake_post)
    earlier = [{"n": 1, "kind": "pothole", "photos": ["a"]}, {"n": 2, "kind": "pothole", "photos": ["b"]}]
    new = {"kind": "pothole", "photos": ["c"]}
    assert foundry.pick_same(new, earlier) == (2, 0.93)
    assert calls[0]["model"] == "judge-model"
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert json.loads(calls[0]["messages"][-1]["content"]) == {"new": new, "earlier": earlier}
    assert foundry.pick_same(new, earlier) == (None, 0.1)
    with pytest.raises(foundry.FoundryUnavailable):
        foundry.pick_same(new, earlier)  # unreadable reply
    assert foundry.pick_same(new, earlier) == (None, 0.0)  # a number that was not offered


def test_capabilities_report_the_same_report_check(client, monkeypatch):
    for name in FOUNDRY:
        monkeypatch.delenv(name, raising=False)
    same = client.get("/api/v1/system/capabilities").json()["semantic_matching"]["same_report"]
    assert same["available"] is False
    for name, value in FOUNDRY.items():
        monkeypatch.setenv(name, value)
    same = client.get("/api/v1/system/capabilities").json()["semantic_matching"]["same_report"]
    assert same == {"available": True, "provider": "azure_foundry", "vision_model": "vision-model", "judge_model": "judge-model", "requires_consent": list(CONSENTS)}


# --- matching ----------------------------------------------------------------------------------

def test_another_angle_is_matched_through_photo_descriptions_only(client, foundry):
    foundry["verdict"] = same_scene
    first = citizen(client, "foundry-first@example.com")
    issue_id = reported(client, first, "green", "foundry-first", description="Private words the first citizen wrote")

    second = citizen(client, "foundry-second@example.com")
    match = related(client, second, draft_with_photo(client, second, "olive", point="beta"))["likely_same"]
    assert match["issue_id"] == issue_id and match["match"] == "photo" and match["yours"] is False
    shown = foundry["judged"][-1]
    assert shown["new"]["photos"] == [SCENES[(128, 128, 0)]]
    # The other citizen's report reaches the model only as its kind and photo description.
    assert shown["earlier"] == [{"n": 1, "kind": "pothole", "photos": [SCENES[(0, 128, 0)]]}]
    assert "Private words" not in json.dumps(shown)


def test_the_judge_saying_no_or_being_unsure_offers_nothing(client, foundry):
    first = citizen(client, "unsure-first@example.com")
    reported(client, first, "green", "unsure-first")
    second = citizen(client, "unsure-second@example.com")
    foundry["verdict"] = lambda new, earlier: (None, 0.9)
    assert related(client, second, draft_with_photo(client, second, "red", point="beta"))["likely_same"] is None
    foundry["verdict"] = lambda new, earlier: (1, 0.5)
    assert related(client, second, draft_with_photo(client, second, "olive", point="beta"))["likely_same"] is None


def test_only_close_reports_of_the_same_kind_reach_the_judge(client, foundry):
    foundry["verdict"] = same_scene
    first = citizen(client, "near-first@example.com")
    reported(client, first, "green", "near-first")
    second = citizen(client, "near-second@example.com")
    far = draft_with_photo(client, second, "olive", latitude=12.9766, longitude=77.5946)  # about 550 m away
    judged_before = len(foundry["judged"])
    assert related(client, second, far)["likely_same"] is None
    assert len(foundry["judged"]) == judged_before


def test_without_consent_nothing_is_described_or_judged(client, foundry):
    foundry["verdict"] = same_scene
    first = citizen(client, "noconsent-first@example.com")
    reported(client, first, "green", "noconsent-first")
    described, judged = len(foundry["described"]), len(foundry["judged"])
    for consents in ((), ("EXTERNAL_IMAGE_PROCESSING",), ("EXTERNAL_LANGUAGE_MODEL_PROCESSING",)):
        second = citizen(client, f"noconsent-{len(consents)}-{'-'.join(consents).lower() or 'none'}@example.com", consents)
        assert related(client, second, draft_with_photo(client, second, "olive", point="beta"))["likely_same"] is None
    assert len(foundry["described"]) == described and len(foundry["judged"]) == judged


def test_a_report_whose_photo_was_never_described_cannot_be_matched_by_someone_else(client, foundry):
    foundry["verdict"] = same_scene
    first = citizen(client, "undescribed-first@example.com", consents=())
    reported(client, first, "green", "undescribed-first")  # no consent: its photo is never described
    second = citizen(client, "undescribed-second@example.com")
    assert related(client, second, draft_with_photo(client, second, "olive", point="beta"))["likely_same"] is None
    assert (0, 128, 0) not in foundry["described"]


def test_your_own_report_without_photos_is_matched_on_words(client, foundry):
    foundry["verdict"] = lambda new, earlier: (earlier[0]["n"], 0.8) if new.get("words") and earlier[0].get("words") else (None, 0.0)
    owner = citizen(client, "words-owner@example.com")
    issue_id = reported(client, owner, None, "words-first", public=False, description="Pothole outside the ration shop")
    match = related(client, owner, draft_with_photo(client, owner, None, point="beta", public=False, description="Hole in the road near the ration shop"))["likely_same"]
    assert match == {**match, "issue_id": issue_id, "match": "words", "yours": True}


def test_a_provider_failure_is_reported_not_raised(client, foundry, monkeypatch):
    import app.semantic as semantic
    from app.foundry import FoundryUnavailable

    first = citizen(client, "failure-first@example.com")
    reported(client, first, "green", "failure-first")

    def broken(new, earlier):
        raise FoundryUnavailable("Azure AI Foundry request failed")

    monkeypatch.setattr(semantic, "pick_same", broken)
    second = citizen(client, "failure-second@example.com")
    body = related(client, second, draft_with_photo(client, second, "olive", point="beta"))
    assert body["likely_same"] is None
    assert "Azure AI Foundry request failed" in body["limitations"]


def test_deleting_a_photo_removes_its_description(client, foundry):
    from contextlib import contextmanager
    from sqlalchemy import select
    from app.db import session
    from app.main import app
    from app.models import PhotoDescription

    @contextmanager
    def SessionLocal():
        generator = app.dependency_overrides[session]()
        try:
            yield next(generator)
        finally:
            generator.close()

    owner = citizen(client, "delete-photo@example.com")
    draft = draft_with_photo(client, owner, "green")
    related(client, owner, draft)
    evidence_id = draft["evidence_ids"][0]
    with SessionLocal() as db:
        assert db.scalar(select(PhotoDescription).where(PhotoDescription.evidence_id == evidence_id)) is not None
    assert client.delete(f"/api/v1/evidence/{evidence_id}", headers=owner).status_code == 204
    with SessionLocal() as db:
        assert db.scalar(select(PhotoDescription).where(PhotoDescription.evidence_id == evidence_id)) is None
