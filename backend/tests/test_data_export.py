import io
from PIL import Image
from test_api import auth, client
from fixture_data import draft_json, map_point


def test_owner_scoped_export_paginates_and_omits_secrets(client):
    owner = auth(client, "export-owner@example.com")
    other = auth(client, "export-other@example.com")
    def make_case(headers, description, key):
        draft = client.post("/api/v1/complaint-drafts", headers=headers, json={"category": "pothole", "description": description, "location": "Synthetic test location", **map_point()}).json()
        assert client.post(f"/api/v1/complaint-drafts/{draft['id']}/confirm?version=1", headers=headers).status_code == 200
        case = client.post("/api/v1/cases", headers={**headers, "Idempotency-Key": key}, json={"draft_id": draft["id"]}).json()
        return draft["id"], case["id"]
    _, first_case = make_case(owner, "Owner first synthetic pothole", "one")
    _, second_case = make_case(owner, "Owner second synthetic pothole", "two")
    _, other_case = make_case(other, "Other citizen private description", "other")
    assert client.post(
        f"/api/v1/cases/{second_case}/cancellation",
        headers={**owner, "Idempotency-Key": "cancel-for-export"},
        json={"reason": "No longer needed"},
    ).status_code == 200
    consent = {"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"}
    assert client.post("/api/v1/users/me/consents", headers=owner, json=consent).status_code == 201
    cid = client.post("/api/v1/conversations", headers=owner, json={}).json()["id"]
    assert client.post(f"/api/v1/conversations/{cid}/messages", headers={**owner, "Idempotency-Key": "category"}, json={"content": "pothole", "expected_revision": 0}).status_code == 200
    assert client.post("/api/v1/users/me/consents", headers=owner, json={**consent, "granted": False}).status_code == 201
    image = io.BytesIO(); Image.new("RGB", (20, 20), "red").save(image, "PNG")
    draft_id = client.post("/api/v1/complaint-drafts", headers=owner, json={"category": "pothole", "description": "Unsubmitted synthetic image draft", "location": "Test location", **map_point()}).json()["id"]
    upload = client.post("/api/v1/evidence", headers=owner, data={"draft_id": draft_id, "consent": "true"}, files={"file": ("synthetic.png", image.getvalue(), "image/png")})
    assert upload.status_code == 201
    index = client.get("/api/v1/users/me/data-export", headers=owner)
    assert index.status_code == 200 and index.headers["cache-control"] == "private, no-store"
    assert not index.json()["complete_archive"] and index.json()["account"]["email"] == "export-owner@example.com"
    assert "password_hash" not in index.text and "refresh_token" not in index.text
    first = client.get("/api/v1/users/me/data-export/cases?limit=1", headers=owner)
    assert first.status_code == 200 and first.headers["cache-control"] == "private, no-store"
    assert first.json()["next_cursor"]
    second = client.get("/api/v1/users/me/data-export/cases", headers=owner, params={"limit": 1, "cursor": first.json()["next_cursor"]})
    ids = {first.json()["items"][0]["id"], second.json()["items"][0]["id"]}
    assert ids == {first_case, second_case} and other_case not in ids
    assert second.json()["next_cursor"] is None
    for section in index.json()["sections"]:
        result = client.get(f"/api/v1/users/me/data-export/{section}", headers=owner)
        assert result.status_code == 200, (section, result.text)
        assert "Other citizen private description" not in result.text
        assert other_case not in result.text
    conversations = client.get("/api/v1/users/me/data-export/conversations", headers=owner).json()["items"]
    assert conversations[0]["id"] == cid and "_workflow_thread" not in conversations[0]["state"]
    assert any(item["content"] == "pothole" for item in client.get("/api/v1/users/me/data-export/messages", headers=owner).json()["items"])
    assert any(item["result"]["status"] == "CANCELLED" for item in client.get("/api/v1/users/me/data-export/case_operations", headers=owner).json()["items"])
    assert client.get("/api/v1/users/me/data-export/auth_sessions", headers=owner).json()["items"]
    combined_new_sections = (
        client.get("/api/v1/users/me/data-export/auth_sessions", headers=owner).text
        + client.get("/api/v1/users/me/data-export/case_operations", headers=owner).text
        + client.get("/api/v1/users/me/data-export/conversation_turns", headers=owner).text
    )
    assert "refresh_hash" not in combined_new_sections and "request_hash" not in combined_new_sections and "idempotency_key" not in combined_new_sections
    evidence = client.get("/api/v1/users/me/data-export/evidence", headers=owner).json()["items"]
    assert len(evidence) == 1 and "data" not in evidence[0]
    assert client.get(evidence[0]["content_url"], headers=owner).status_code == 200
    assert client.get(evidence[0]["content_url"], headers=other).status_code == 404
    download = client.get(f"/api/v1/evidence/{evidence[0]['id']}/download", headers=owner)
    assert download.status_code == 200
    assert download.headers["cache-control"] == "private, no-store"
    assert download.headers["content-disposition"].startswith('attachment; filename="nagarsuno-evidence-')
    assert client.get(f"/api/v1/evidence/{evidence[0]['id']}/download", headers=other).status_code == 404
    assert client.get("/api/v1/users/me/data-export/cases?limit=101", headers=owner).status_code == 422
    assert client.get("/api/v1/users/me/data-export/cases?cursor=bad", headers=owner).status_code == 422
    assert client.get("/api/v1/users/me/data-export/missing", headers=owner).status_code == 404
    assert client.get("/api/v1/users/me/data-export").status_code in (401, 403)
