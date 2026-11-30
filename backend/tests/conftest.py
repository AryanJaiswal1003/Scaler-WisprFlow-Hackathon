"""Windows sandbox workaround.

The local sandbox denies file operations on ``\\\\?\\``-prefixed
(extended-length) paths — pytest's basetemp ``resolve()`` produces exactly that
prefix — and denies access to directories created with a restrictive mode
(pytest creates tmp dirs with ``mode=0o700``). Patch the affected ``os``
functions to normalize the prefix and drop the mode argument. This weakens
normal filesystem semantics, so it is disabled unless explicitly requested on
Windows with NAGARSUNO_TMP_SHIM=1.
"""

import functools
import os
import sys
from typing import Literal

# The app fails closed when APP_ENV is unset (PL-1); the suite runs as development
# unless a test changes it.
os.environ.setdefault("APP_ENV", "development")


def _normalize(path):
    if isinstance(path, str) and path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _patch(name, drop_mode=False):
    original = getattr(os, name)

    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        if drop_mode:
            args = [args[0]] + list(args[2:]) if len(args) > 1 else list(args)
            kwargs.pop("mode", None)
            args = tuple(args)
        if args:
            args = (_normalize(args[0]),) + tuple(args[1:])
        return original(*args, **kwargs)

    setattr(os, name, wrapper)


if sys.platform == "win32" and os.environ.get("NAGARSUNO_TMP_SHIM") == "1":
    for _name in [
        "mkdir", "rmdir", "scandir", "listdir", "remove", "unlink", "stat",
        "lstat", "chmod", "rename", "replace", "walk", "readlink", "symlink", "link",
    ]:
        if hasattr(os, _name):
            _patch(_name, drop_mode=(_name == "mkdir"))
    print("SHIM ACTIVE", file=sys.stderr)


def demo_login_payload(*, persona: Literal["citizen", "officer"], group_id: str | None = None) -> dict:
    payload: dict[str, str] = {"persona": persona}
    if group_id is not None:
        payload["group_id"] = group_id
    return payload


def demo_login(client, *, persona: Literal["citizen", "officer"], group_id: str | None = None) -> dict:
    """Authenticate using the public demo-login contract and fail fast on schema drift."""
    response = client.post("/api/v1/auth/demo", json=demo_login_payload(persona=persona, group_id=group_id))
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    assert "access_token" in body and isinstance(body["access_token"], str) and body["access_token"]
    assert body.get("role") == persona
    return body


def demo_headers(client, *, persona: Literal["citizen", "officer"], group_id: str | None = None) -> dict[str, str]:
    token = demo_login(client, persona=persona, group_id=group_id)["access_token"]
    return {"Authorization": "Bearer " + token}
