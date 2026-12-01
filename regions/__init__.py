"""Local yard packs — one sub-package per area, switched on by the user's ZIP.

A pack is a folder here (say regions/chicago/) whose __init__.py defines:

    NAME = "Chicago"
    CENTER = (41.88, -87.63)     # lat, lon
    RADIUS = 120                 # miles: on when the user's ZIP is within this
    ADAPTERS = [...]             # same shape as adapters.ADAPTERS; may be []
    def search_links(params)     # optional; [{"group", "label", "url"}, ...]

and, optionally, a yards.json beside it: the call list shown on the dashboard.
Nothing else needs editing. Copy regions/central_texas to start.
"""
from __future__ import annotations

import importlib
import json
import pkgutil
from pathlib import Path

from adapters.geo import Home, haversine_miles

PACKS = []
for _m in pkgutil.iter_modules(__path__):
    if _m.ispkg:
        try:
            PACKS.append(importlib.import_module(f"{__name__}.{_m.name}"))
        except Exception as exc:  # noqa: BLE001 — a broken pack shouldn't take the app down
            print(f"[regions] skipped {_m.name}: {exc}", flush=True)


def active(home: Home) -> list:
    return [p for p in PACKS if haversine_miles(home.at, p.CENTER) <= p.RADIUS]


def yards(home: Home) -> list[dict]:
    """Every active pack's call list, nearest first."""
    out = []
    for p in active(home):
        path = Path(p.__file__).parent / "yards.json"
        if path.exists():
            out += json.loads(path.read_text(encoding="utf-8"))
    for y in out:
        if y.get("lat") is not None:
            y["distanceMi"] = round(home.miles_to(y["lat"], y["lon"]))
    return sorted(out, key=lambda y: y.get("distanceMi", 9999))
