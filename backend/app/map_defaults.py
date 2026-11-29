"""Load map viewport defaults from fixture or environment. No city coordinates live in call sites."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

_FIXTURE = Path(__file__).resolve().parents[2] / "datasets" / "civic-fixtures" / "map-defaults.json"


@lru_cache(maxsize=1)
def map_capabilities() -> dict:
    data = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    center = data["default_center"]
    latitude = os.getenv("MAP_DEFAULT_LATITUDE")
    longitude = os.getenv("MAP_DEFAULT_LONGITUDE")
    zoom = os.getenv("MAP_DEFAULT_ZOOM")
    style_url = os.getenv("MAP_STYLE_URL") or data.get("style_url") or "https://tiles.openfreemap.org/styles/liberty"
    return {
        "geocoder": False,
        "public_geojson": True,
        "style_url": str(style_url),
        "default_center": {
            "latitude": float(latitude) if latitude not in (None, "") else float(center["latitude"]),
            "longitude": float(longitude) if longitude not in (None, "") else float(center["longitude"]),
            "zoom": float(zoom) if zoom not in (None, "") else float(center["zoom"]),
        },
    }
