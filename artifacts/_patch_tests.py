"""Merge fixture map points into draft create payloads that lack coordinates."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(r"d:\Scaler-WisprFlow-Hackathon\backend\tests")
IMPORT = "from fixture_data import draft_json, map_point\n"
POINT_EXPR = "**map_point()"


def ensure_import(text: str) -> str:
    if "from fixture_data import" in text:
        return text
    lines = text.splitlines(keepends=True)
    insert_at = 0
    for i, line in enumerate(lines):
        if line.startswith("from ") or line.startswith("import "):
            insert_at = i + 1
        elif line.strip() == "":
            continue
        else:
            break
    lines.insert(insert_at, IMPORT)
    return "".join(lines)


def patch_inline_dicts(text: str) -> str:
    pattern = re.compile(
        r'(client\.post\(\s*"/api/v1/complaint-drafts"[^\n]*json=\{)([^}]*?)(\})',
        re.S,
    )

    def repl(match: re.Match[str]) -> str:
        prefix, body, suffix = match.group(1), match.group(2), match.group(3)
        if "latitude" in body or "map_point(" in body or "draft_json(" in body:
            return match.group(0)
        trimmed = body.rstrip()
        if trimmed and not trimmed.rstrip().endswith(","):
            trimmed = trimmed.rstrip() + ", "
        return f"{prefix}{trimmed}{POINT_EXPR}{suffix}"

    return pattern.sub(repl, text)


def main() -> None:
    for path in sorted(ROOT.glob("test_*.py")):
        original = path.read_text(encoding="utf-8")
        updated = patch_inline_dicts(original)
        if updated == original:
            continue
        updated = ensure_import(updated)
        path.write_text(updated, encoding="utf-8")
        print(f"patched {path.name}")


if __name__ == "__main__":
    main()
