from pathlib import Path
import re

files = {
    "test_api.py": [
        (
            'body = {"category": "pothole", "description": "Road is badly damaged near school", "location": "Test street"}',
            'body = {"category": "pothole", "description": "Road is badly damaged near school", "location": "Test street", **map_point()}',
        ),
        (
            'body = {"category": "pothole", "description": "Large pothole near the school", "location": "Test street"}',
            'body = {"category": "pothole", "description": "Large pothole near the school", "location": "Test street", **map_point()}',
        ),
    ],
    "test_notifications.py": [
        (
            'body = {"category": "pothole", "description": "Large pothole near the road", "location": "Test street"}',
            'from fixture_data import map_point\n    body = {"category": "pothole", "description": "Large pothole near the road", "location": "Test street", **map_point()}',
        ),
    ],
    "test_routing.py": [
        (
            'body = {"category": "pothole", "description": "Pothole with a leaking water pipeline", "location": "Test street"}',
            'from fixture_data import map_point\n    body = {"category": "pothole", "description": "Pothole with a leaking water pipeline", "location": "Test street", **map_point()}',
        ),
    ],
    "test_domain_catalogue.py": [
        (
            'edited = {"category": "pothole", "description": secret, "location": "Near test market"}',
            'from fixture_data import map_point\n    edited = {"category": "pothole", "description": secret, "location": "Near test market", **map_point()}',
        ),
    ],
}

root = Path(r"d:\Scaler-WisprFlow-Hackathon\backend\tests")
for name, pairs in files.items():
    path = root / name
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        if old not in text:
            print(f"missing in {name}: {old[:60]}")
            continue
        text = text.replace(old, new, 1)
    if "from fixture_data import map_point" not in text and "map_point()" in text:
        lines = text.splitlines(keepends=True)
        idx = 0
        for i, line in enumerate(lines):
            if line.startswith("import ") or line.startswith("from "):
                idx = i + 1
        lines.insert(idx, "from fixture_data import map_point\n")
        text = "".join(lines)
    path.write_text(text, encoding="utf-8")
    print("updated", name)

# conversation flows: after draft_id, patch map point before confirm
conv_patches = {
    "test_api.py": (
        "assert client.post(\"/api/v1/cases\", headers={**user, \"Idempotency-Key\": \"intake\"}, json={\"draft_id\": draft_id}).status_code == 409\n"
        "    assert send(\"extra\").status_code == 409\n"
        "    assert client.post(f\"/api/v1/complaint-drafts/{draft_id}/confirm?version=1\", headers=user).status_code == 200\n"
    ,
        "assert client.post(\"/api/v1/cases\", headers={**user, \"Idempotency-Key\": \"intake\"}, json={\"draft_id\": draft_id}).status_code == 409\n"
        "    assert send(\"extra\").status_code == 409\n"
        "    assert client.patch(f\"/api/v1/complaint-drafts/{draft_id}\", headers=user, json={\"category\": \"pothole\", \"description\": \"A pothole with a leaking water pipeline\", \"location\": \"Near the bus stop\", **map_point()}).status_code == 200\n"
        "    assert client.post(f\"/api/v1/complaint-drafts/{draft_id}/confirm?version=2\", headers=user).status_code == 200\n"
    ),
    "test_conversation_deletion.py": (
        "draft_id = response.json()[\"draft_id\"]\n"
        "    assert client.post(f\"/api/v1/complaint-drafts/{draft_id}/confirm?version=1\", headers=owner).status_code == 200\n"
    ,
        "draft_id = response.json()[\"draft_id\"]\n"
        "    from fixture_data import map_point\n"
        "    assert client.patch(f\"/api/v1/complaint-drafts/{draft_id}\", headers=owner, json={\"category\": \"pothole\", \"description\": \"Synthetic road damage\", \"location\": \"Synthetic landmark\", **map_point()}).status_code == 200\n"
        "    assert client.post(f\"/api/v1/complaint-drafts/{draft_id}/confirm?version=2\", headers=owner).status_code == 200\n"
    ),
}

for name, (old, new) in conv_patches.items():
    path = root / name
    text = path.read_text(encoding="utf-8")
    if old not in text:
        print("conv missing", name)
        continue
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print("conv patched", name)
