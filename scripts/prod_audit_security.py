import json
import os
import sys
from dataclasses import dataclass
from uuid import uuid4

import httpx


BASE_URL = os.getenv("NAGARSUNO_PROD_BASE", "https://129.159.236.63.nip.io").rstrip("/")


@dataclass(frozen=True)
class Session:
    access_token: str
    refresh_token: str
    role: str


def die(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(2)


def ok(message: str) -> None:
    print(f"OK: {message}")


def request(client: httpx.Client, method: str, path: str, *, token: str | None = None, **kwargs) -> httpx.Response:
    headers = kwargs.pop("headers", {})
    if token:
        headers = {**headers, "Authorization": f"Bearer {token}"}
    return client.request(method, f"{BASE_URL}{path}", headers=headers, **kwargs)


def demo_login(client: httpx.Client, persona: str) -> Session:
    response = request(client, "POST", "/api/v1/auth/demo", json={"persona": persona})
    if response.status_code != 200:
        die(f"demo login {persona} expected 200, got {response.status_code}: {response.text[:200]}")
    body = response.json()
    for key in ("access_token", "refresh_token", "role"):
        if key not in body:
            die(f"demo login response missing {key}")
    return Session(access_token=body["access_token"], refresh_token=body["refresh_token"], role=body["role"])


def me(client: httpx.Client, session: Session) -> dict:
    response = request(client, "GET", "/api/v1/users/me", token=session.access_token)
    if response.status_code != 200:
        die(f"/users/me expected 200, got {response.status_code}: {response.text[:200]}")
    body = response.json()
    if "id" not in body or "role" not in body:
        die("/users/me missing id/role")
    return body


def policy_version(client: httpx.Client) -> str:
    response = request(client, "GET", "/api/v1/privacy/policy")
    if response.status_code != 200:
        die(f"/privacy/policy expected 200, got {response.status_code}")
    version = response.json().get("version")
    if not isinstance(version, str) or not version:
        die("/privacy/policy missing version")
    return version


def grant_conversation_storage(client: httpx.Client, session: Session, version: str) -> None:
    response = request(
        client,
        "POST",
        "/api/v1/users/me/consents",
        token=session.access_token,
        json={"purpose": "CONVERSATION_STORAGE", "granted": True, "policy_version": version},
    )
    if response.status_code != 201:
        die(f"consent grant expected 201, got {response.status_code}: {response.text[:200]}")


def create_conversation(client: httpx.Client, session: Session, interface_language: str = "en") -> str:
    response = request(
        client,
        "POST",
        "/api/v1/conversations",
        token=session.access_token,
        json={"interface_language": interface_language},
    )
    if response.status_code != 201:
        die(f"create conversation expected 201, got {response.status_code}: {response.text[:200]}")
    cid = response.json().get("id")
    if not isinstance(cid, str) or not cid:
        die("conversation create missing id")
    return cid


def conversation_state(client: httpx.Client, session: Session, conversation_id: str) -> dict:
    response = request(client, "GET", f"/api/v1/conversations/{conversation_id}/state", token=session.access_token)
    if response.status_code != 200:
        die(f"conversation state expected 200, got {response.status_code}: {response.text[:200]}")
    return response.json()


def answer_conversation(client: httpx.Client, session: Session, conversation_id: str, *, expected_revision: int, content: str) -> None:
    response = request(
        client,
        "POST",
        f"/api/v1/conversations/{conversation_id}/messages",
        token=session.access_token,
        headers={"idempotency-key": uuid4().hex},
        json={"expected_revision": expected_revision, "content": content},
    )
    if response.status_code != 200:
        die(f"conversation message expected 200, got {response.status_code}: {response.text[:200]}")


def main() -> None:
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        ok(f"target={BASE_URL}")

        # Unauthenticated probes (should never succeed).
        unauth = request(client, "GET", "/api/v1/users/me")
        if unauth.status_code in (200, 201):
            die("unauthenticated /users/me unexpectedly succeeded")
        ok(f"unauthenticated /users/me blocked ({unauth.status_code})")

        unauth_cases = request(client, "GET", "/api/v1/cases")
        if unauth_cases.status_code in (200, 201):
            die("unauthenticated /cases unexpectedly succeeded")
        ok(f"unauthenticated /cases blocked ({unauth_cases.status_code})")

        # Demo login isolation: two demo citizens should be distinct identities.
        citizen1 = demo_login(client, "citizen")
        citizen2 = demo_login(client, "citizen")
        if citizen1.access_token == citizen2.access_token:
            die("demo citizens returned identical access tokens")

        me1 = me(client, citizen1)
        me2 = me(client, citizen2)
        if me1["id"] == me2["id"]:
            die("demo citizens resolved to the same user id (shared demo account leak)")
        ok(f"demo citizens isolated (id1={me1['id']}, id2={me2['id']})")

        # Fresh demo citizens should not see each other's cases.
        cases1 = request(client, "GET", "/api/v1/cases", token=citizen1.access_token)
        cases2 = request(client, "GET", "/api/v1/cases", token=citizen2.access_token)
        if cases1.status_code != 200 or cases2.status_code != 200:
            die("expected /cases 200 for authenticated citizens")
        ok("authenticated /cases readable")

        # Evidence object-level auth: user2 cannot read user1 evidence.
        version = policy_version(client)
        grant_conversation_storage(client, citizen1, version)
        conversation_id = create_conversation(client, citizen1, "en")
        state0 = conversation_state(client, citizen1, conversation_id)
        if state0.get("revision") != 0:
            die(f"expected new conversation revision 0, got {state0.get('revision')}")

        # Progress intake until a draft exists.
        answer_conversation(client, citizen1, conversation_id, expected_revision=0, content="Streetlight")
        state1 = conversation_state(client, citizen1, conversation_id)
        if state1.get("revision") != 1:
            die(f"expected revision 1 after category, got {state1.get('revision')}")
        if not state1.get("draft_id"):
            answer_conversation(client, citizen1, conversation_id, expected_revision=1, content="Streetlight not working near the park entrance.")
        state2 = conversation_state(client, citizen1, conversation_id)
        if not state2.get("draft_id"):
            # Location step usually triggers draft creation.
            expected = state2.get("revision")
            if not isinstance(expected, int):
                die("conversation revision is not an int")
            answer_conversation(client, citizen1, conversation_id, expected_revision=expected, content="Near the demonstration market in Bengaluru.")
            state2 = conversation_state(client, citizen1, conversation_id)

        draft_id = state2.get("draft_id")
        if not isinstance(draft_id, str) or not draft_id:
            die(f"draft_id not created after two answers (state pending={state2.get('pending')}, rev={state2.get('revision')})")
        ok(f"draft created (draft_id={draft_id})")

        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?"
            b"\x00\x05\xfe\x02\xfeA\x89\x9e\x1b\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        upload = request(
            client,
            "POST",
            "/api/v1/evidence",
            token=citizen1.access_token,
            files={"file": ("audit.png", png, "image/png")},
            data={"draft_id": draft_id, "consent": "true"},
        )
        if upload.status_code != 201:
            die(f"evidence upload expected 201, got {upload.status_code}: {upload.text[:200]}")
        evidence_id = upload.json().get("id")
        if not evidence_id:
            die("evidence upload missing id")
        ok(f"evidence uploaded (id={evidence_id})")

        read_owner = request(client, "GET", f"/api/v1/evidence/{evidence_id}", token=citizen1.access_token)
        if read_owner.status_code != 200:
            die(f"owner evidence read expected 200, got {read_owner.status_code}")
        ok("owner evidence read ok")

        read_other = request(client, "GET", f"/api/v1/evidence/{evidence_id}", token=citizen2.access_token)
        if read_other.status_code != 404:
            die(f"other-user evidence read expected 404, got {read_other.status_code}")
        ok("evidence is owner-isolated (other user gets 404)")

        # Demo admin should not be accepted in production (schema now forbids it).
        admin_attempt = request(client, "POST", "/api/v1/auth/demo", json={"persona": "admin"})
        if admin_attempt.status_code == 200:
            die("demo admin unexpectedly succeeded")
        ok(f"demo admin blocked ({admin_attempt.status_code})")

        # CORS sanity: random Origin should not get wildcard unless explicitly allowed by app.
        cors = request(client, "GET", "/api/v1/system/capabilities", headers={"Origin": "https://evil.example"})
        acao = cors.headers.get("access-control-allow-origin")
        if acao == "*":
            die("CORS is wildcard for capabilities endpoint")
        ok(f"CORS allow-origin={acao!r} (capabilities)")

        # Print a compact JSON summary for archival.
        summary = {
            "base": BASE_URL,
            "demo_users_distinct": me1["id"] != me2["id"],
            "unauth_users_me_status": unauth.status_code,
            "unauth_cases_status": unauth_cases.status_code,
            "evidence_other_user_status": read_other.status_code,
            "cors_allow_origin": acao,
        }
        print("SUMMARY_JSON=" + json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()

