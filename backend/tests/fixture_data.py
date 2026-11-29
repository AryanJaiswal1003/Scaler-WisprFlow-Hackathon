"""Load synthetic civic fixture files for tests. Application code must not embed these values."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_POINTS = _ROOT / "datasets" / "civic-fixtures" / "test-map-points.json"


@lru_cache(maxsize=1)
def _points() -> dict:
    return json.loads(_POINTS.read_text(encoding="utf-8"))["points"]


def map_point(name: str = "alpha") -> dict:
    point = _points()[name]
    return {
        "latitude": point["latitude"],
        "longitude": point["longitude"],
        "location_source": point["location_source"],
        "location_uncertainty_m": point["location_uncertainty_m"],
    }


def draft_json(*, category: str, description: str, location: str, point: str = "alpha", **extra) -> dict:
    payload = {"category": category, "description": description, "location": location, **map_point(point)}
    payload.update(extra)
    return payload
