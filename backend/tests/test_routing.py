import json
from pathlib import Path
from test_api import auth, client
from app.routing import evaluate

def test_source_backed_routing_explains_candidates_and_dependency():
    result = evaluate("pothole", "Description text is retained but not inspected for routing")
    assert result["mode"] == "source_backed_rules" and not result["jurisdiction_verified"] and result["review_required"]
    assert {candidate["rule_id"] for candidate in result["candidates"]} == {"bwssb-water-sewer-review", "bbmp-road-defect"}
    assert result["dependencies"][0]["task"] == "road" and result["dependencies"][0]["prerequisite"] == "water"
    assert any("official sources" in warning or "source-backed" in warning for warning in result["limitations"])
    assert evaluate("unknown", "water leak pipeline pothole garbage streetlight")["tasks"][0]["key"] == "review"

def test_rule_changes_require_new_review_and_do_not_change_created_case(client, tmp_path, monkeypatch):
    rules_path = Path(__file__).resolve().parents[1] / "app" / "data" / "routing_rules.json"
    rules = json.loads(rules_path.read_text(encoding="utf-8"))
    temp_rules = tmp_path / "rules.json"
    temp_rules.write_text(json.dumps(rules), encoding="utf-8")
    monkeypatch.setenv("ROUTING_RULES_PATH", str(temp_rules))
    owner = auth(client, "routing-owner@example.com")
    from fixture_data import map_point
    body = {"category": "pothole", "description": "Pothole with a leaking water pipeline", "location": "Test street", **map_point()}
    draft = client.post("/api/v1/complaint-drafts", headers=owner, json=body).json()
    draft_id = draft["id"]
    old_hash = draft["routing_preview"]["rules_hash"]
    rules["version"] = "test-review-1"; temp_rules.write_text(json.dumps(rules), encoding="utf-8")
    assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=1", headers=owner).status_code == 409
    assert client.post(f"/api/v1/complaint-drafts/{draft_id}/approval-workflows?version=1", headers=owner).status_code == 409
    edited = client.patch(f"/api/v1/complaint-drafts/{draft_id}", headers=owner, json=body).json()
    assert edited["routing_preview"]["rules_hash"] != old_hash
    assert client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=2", headers=owner).status_code == 200
    rules["version"] = "test-review-2"; temp_rules.write_text(json.dumps(rules), encoding="utf-8")
    submit_headers = {**owner, "Idempotency-Key": "route-change"}
    assert client.post("/api/v1/cases", headers=submit_headers, json={"draft_id": draft_id}).status_code == 409
    reviewed = client.patch(f"/api/v1/complaint-drafts/{draft_id}", headers=owner, json=body).json()
    client.post(f"/api/v1/complaint-drafts/{draft_id}/confirm?version=3", headers=owner)
    submitted = client.post("/api/v1/cases", headers=submit_headers, json={"draft_id": draft_id})
    assert submitted.status_code == 201
    case_id = submitted.json()["id"]
    rules["version"] = "test-review-3"; temp_rules.write_text(json.dumps(rules), encoding="utf-8")
    case = client.get(f"/api/v1/cases/{case_id}", headers=owner).json()
    assert case["routing_snapshot"]["rules_hash"] == reviewed["routing_preview"]["rules_hash"]
    assert case["routing_snapshot"]["rules_version"] == "test-review-2"
    assert client.post("/api/v1/cases", headers=submit_headers, json={"draft_id": draft_id}).json()["id"] == case_id
