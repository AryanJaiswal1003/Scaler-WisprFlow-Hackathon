from fixture_data import draft_json
from test_api import auth, client


def test_azure_text_embedding_candidates_do_not_auto_link(client, monkeypatch):
    from app.embeddings import EmbeddingResult
    import app.semantic as semantic

    vectors = iter([[1.0, 0.0], [1.0, 0.0]])

    def fake_embed_text(text: str):
        return EmbeddingResult(vector=next(vectors), provider="azure_openai", model="test-embedding")

    monkeypatch.setattr(semantic, "embed_text", fake_embed_text)

    citizen = auth(client, "semantic-citizen@example.com")
    assert client.post("/api/v1/users/me/consents", headers=citizen, json={"purpose": "EXTERNAL_LANGUAGE_MODEL_PROCESSING", "granted": True, "policy_version": "v1"}).status_code == 201

    existing = client.post(
        "/api/v1/complaint-drafts",
        headers=citizen,
        json=draft_json(category="pothole", description="Road crater outside the school gate", location="School gate", point="alpha", public_issue=True),
    ).json()
    assert client.post(f"/api/v1/complaint-drafts/{existing['id']}/confirm?version={existing['version']}", headers=citizen).status_code == 200
    existing_case_id = client.post("/api/v1/cases", headers={**citizen, "Idempotency-Key": "semantic-existing"}, json={"draft_id": existing["id"]}).json()["id"]
    existing_issue_id = client.get(f"/api/v1/cases/{existing_case_id}", headers=citizen).json()["issue"]["id"]

    draft = client.post(
        "/api/v1/complaint-drafts",
        headers=citizen,
        json=draft_json(category="road_damage", description="Dangerous road cavity near the school entrance", location="School entrance", point="beta"),
    ).json()
    related = client.get(f"/api/v1/complaint-drafts/{draft['id']}/related-issues?radius_m=1", headers=citizen)
    assert related.status_code == 200, related.text
    body = related.json()
    match = next(item for item in body["candidates"] if item["issue_id"] == existing_issue_id)
    assert match["semantic_provider"] == "azure"
    assert match["semantic_score"] == 1.0
    assert body["semantic"] == {"available": True, "text_allowed": True, "image_allowed": False, "provider": "azure"}
    recurrence = client.get(f"/api/v1/issues/{existing_issue_id}/recurrence", headers=citizen).json()
    assert recurrence["confirmed_links"] == []
    assert recurrence["merged"] is False
