"""Live smoke against the running local stack. Not a unit test."""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
POINTS = json.loads(
    (Path(__file__).resolve().parents[1] / "datasets" / "civic-fixtures" / "test-map-points.json").read_text(encoding="utf-8")
)["points"]["alpha"]


def main() -> int:
    client = httpx.Client(base_url=BASE, timeout=30.0)
    ready = client.get("/health/ready")
    print("ready", ready.status_code, ready.text)
    caps = client.get("/api/v1/system/capabilities").json()
    print("maps", caps.get("maps"))

    def demo(persona: str) -> dict:
        return client.post("/api/v1/auth/demo", json={"persona": persona}).json()

    citizen = demo("citizen")
    officer = demo("officer")
    admin = demo("admin")
    ch = {"Authorization": f"Bearer {citizen['access_token']}"}
    oh = {"Authorization": f"Bearer {officer['access_token']}"}
    ah = {"Authorization": f"Bearer {admin['access_token']}"}
    officer_id = client.get("/api/v1/users/me", headers=oh).json()["id"]

    client.post("/api/v1/users/me/consents", headers=ch, json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": "v1"})
    conversation = client.post("/api/v1/conversations", headers=ch, json={}).json()
    cid = conversation["id"]

    def say(content: str, revision: int) -> dict:
        response = client.post(
            f"/api/v1/conversations/{cid}/messages",
            headers={**ch, "Idempotency-Key": str(uuid.uuid4())},
            json={"content": content, "expected_revision": revision},
        )
        response.raise_for_status()
        return response.json()

    say("pothole", 0)
    say("There is a pothole and a suspected leaking water pipeline.", 1)
    finished = say("Near the demonstration market", 2)
    draft_id = finished["draft_id"]
    print("draft", draft_id)

    patch = client.patch(
        f"/api/v1/complaint-drafts/{draft_id}",
        headers=ch,
        json={
            "category": "pothole",
            "description": "There is a pothole and a suspected leaking water pipeline.",
            "location": "Near the demonstration market",
            **POINTS,
        },
    )
    print("geotag_patch", patch.status_code, patch.text[:200])
    patch.raise_for_status()
    version = patch.json()["version"]

    approval = client.post(f"/api/v1/complaint-drafts/{draft_id}/approval-workflows?version={version}", headers=ch)
    print("approval_start", approval.status_code)
    approval.raise_for_status()
    workflow_id = approval.json()["workflow_id"]
    resume = client.post(
        f"/api/v1/approval-workflows/{workflow_id}/resume",
        headers=ch,
        json={"action": "approve", "draft_version": version},
    )
    print("approval_resume", resume.status_code, resume.json().get("status"))
    resume.raise_for_status()

    created = client.post(
        "/api/v1/cases",
        headers={**ch, "Idempotency-Key": str(uuid.uuid4())},
        json={"draft_id": draft_id},
    )
    print("case", created.status_code, created.text[:200])
    created.raise_for_status()
    case_id = created.json()["id"]
    detail = client.get(f"/api/v1/cases/{case_id}", headers=ch).json()
    issue = detail["issue"]
    print("case_point", issue.get("latitude"), issue.get("longitude"), issue.get("location_source"))
    assert issue["latitude"] is not None and issue["longitude"] is not None

    tasks = detail["tasks"]
    for task in tasks:
        assigned = client.post(f"/api/v1/tasks/{task['id']}/assign", headers=ah, json={"officer_id": officer_id})
        print("assign", task["action"], assigned.status_code)
        assigned.raise_for_status()

    water = next(task for task in tasks if "water" in task["action"].lower() or task["key"] == "water")
    road = next(task for task in tasks if task["id"] != water["id"])
    blocked = client.post(f"/api/v1/tasks/{road['id']}/complete", headers=oh, json={"note": "Too early"})
    print("road_before_water", blocked.status_code)
    assert blocked.status_code == 409
    done = client.post(f"/api/v1/tasks/{water['id']}/complete", headers=oh, json={"note": "Leak inspected"})
    print("water_complete", done.status_code)
    done.raise_for_status()

    response = client.post(
        f"/api/v1/cases/{case_id}/official-responses",
        headers=oh,
        json={"text": "Complaint has been attended to and closed."},
    )
    print("official_response", response.status_code)
    response.raise_for_status()
    resolution = client.get(f"/api/v1/cases/{case_id}/resolution", headers=ch).json()
    print(
        "resolution",
        resolution.get("outcome"),
        "physical=",
        resolution.get("checks_at_assessment", {}).get("physical_resolution_established"),
    )
    assert resolution.get("checks_at_assessment", {}).get("physical_resolution_established") is False

    dispute = client.post(
        f"/api/v1/cases/{case_id}/dispute",
        headers=ch,
        json={"comment": "The pothole is still open and no repair photo was attached.", "assessment_version": resolution["version"]},
    )
    print("dispute", dispute.status_code)
    dispute.raise_for_status()

    dossier = client.post(
        f"/api/v1/cases/{case_id}/escalations",
        headers={**ch, "Idempotency-Key": str(uuid.uuid4())},
    )
    print("escalation", dossier.status_code)
    dossier.raise_for_status()
    escalation_id = dossier.json()["id"]
    approve = client.post(
        f"/api/v1/escalations/{escalation_id}/approve",
        headers=ch,
        json={"version": dossier.json()["version"], "content_hash": dossier.json()["content_hash"]},
    )
    print("escalation_approve", approve.status_code, approve.text[:200])
    approve.raise_for_status()
    export = client.post(f"/api/v1/escalations/{escalation_id}/export", headers=ch)
    print("export", export.status_code, "len=", len(export.text))
    export.raise_for_status()
    print("LIVE_E2E_OK", case_id)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print("LIVE_E2E_FAIL", type(exc).__name__, exc)
        raise
