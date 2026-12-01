"""Row52 adapter — PICK-n-PULL chain inventory (many, not all, states).

Search results are server-rendered with schema.org microdata and fetch fine
with a plain GET (verified live 2026-08-19). Make and model
ids come from their open odata lists (api.row52.com).

VINs are included, which nails the generation: SALJ… = Discovery 1,
SALT… = Discovery Series II — the adapter appends that to the title so the
frontend classifier sorts them correctly.

Its yards are far apart, so the query floor is 250 mi — otherwise many areas
would always get nothing (Austin's nearest are in Dallas / Fort Worth).
"""
from __future__ import annotations

import re
import time
from urllib.parse import quote

from .http_util import get, vin_series
from .vehicle import cached_json

API = "https://api.row52.com/odata/"
MAX_MODELS, MAX_PAGES = 4, 3

_BLOCK_SPLIT = 'itemtype="http://schema.org/Thing/Automobile"'
_META_RE = {
    "vin": re.compile(r'<meta itemprop="vin" content="([^"]+)"'),
    "make": re.compile(r'<meta itemprop="make" content="([^"]+)"'),
    "model": re.compile(r'<meta itemprop="model" content="([^"]+)"'),
    "year": re.compile(r'<meta itemprop="year" content="([^"]+)"'),
}
_IMG_RE = re.compile(r'<img itemprop="image"[\s\S]*?src="([^"]+)"')
_YARD_RE = re.compile(r'<span itemprop="name">\s*<strong>([^<]+)</strong>')
_ADDR_RE = re.compile(r'itemprop="address">([^<]+)<')
_ROW_RE = re.compile(r">Row</h4>\s*<div class=\"list-row-right\">\s*<strong>([^<]+)</strong>")
_DATE_RE = re.compile(r">Added to yard</h4>\s*<div class=\"list-row-right\">\s*<strong>([^<]+)</strong>")


def _ids(veh) -> tuple[int | None, list[int]]:
    """(make id, matching model ids) from Row52's own lists."""
    makes = cached_json("r52_makes", API + "Makes")["value"]
    make_id = next((m["id"] for m in makes if m["name"].upper() == veh.make), None)
    if make_id is None or not veh.model:
        return make_id, []
    models = cached_json(f"r52_models_{make_id}", f"{API}Models?%24filter=makeId%20eq%20{make_id}")["value"]
    return make_id, [m["id"] for m in models if veh.matches_model(m["name"])][:MAX_MODELS]


def _search_url(zip_code: str, distance: int, make_id: int, model_id: int | None) -> str:
    url = (
        f"https://row52.com/Search?ZipCode={quote(zip_code)}&Distance={distance}"
        f"&MakeId={make_id}&Sort=DateAdded&SortDirection=desc"
    )
    if model_id:
        url += f"&ModelId={model_id}"
    return url


def search(params: dict) -> dict:
    veh = params["vehicle"]
    if not veh.make:
        return {"results": [], "errors": []}
    make_id, model_ids = _ids(veh)
    if make_id is None or (veh.model and not model_ids):
        return {"results": [], "errors": []}  # not in their catalog

    distance = max(params["radius"], 250)  # nearest TX yards are DFW (~180+ mi)
    blocks = []
    for model_id in model_ids or [None]:
        url = _search_url(params["zip"], distance, make_id, model_id)
        for n in range(1, MAX_PAGES + 1):
            got = get(url if n == 1 else f"{url}&Page={n}").split(_BLOCK_SPLIT)[1:]
            blocks += [(url, b) for b in got]
            if len(got) < 30:
                break

    results, seen = [], set()
    for url, block in blocks:
        meta = {k: (rx.search(block).group(1) if rx.search(block) else None) for k, rx in _META_RE.items()}
        vin = meta["vin"]
        if not vin or vin in seen:
            continue
        seen.add(vin)
        if not veh.matches_model(meta["model"] or ""):
            continue
        series = vin_series(vin)
        title = " ".join(filter(None, [meta["year"], meta["make"], meta["model"]]))
        if series:
            title += f" — {series}"
        img = _IMG_RE.search(block)
        yard = _YARD_RE.search(block)
        addr = _ADDR_RE.search(block)
        row = _ROW_RE.search(block)
        date_m = _DATE_RE.search(block)
        date_iso = None
        if date_m:
            try:
                date_iso = time.strftime("%Y-%m-%d", time.strptime(date_m.group(1).strip(), "%b %d, %Y"))
            except ValueError:
                pass
        location = ", ".join(filter(None, [
            (yard.group(1).strip() if yard else None),
            (addr.group(1).strip() if addr else None),
        ]))
        if row:
            location += f" · Row {row.group(1).strip()}"
        results.append(
            {
                "source": "row52",
                "sourceLabel": "Row52 (Pick-n-Pull)",
                "id": f"r52-{vin}",
                "vin": vin or None,
                "title": title,
                "url": f"https://row52.com/Vehicle/Index/{vin}",
                "price": None,  # u-pull: flat per-part pricing at the yard
                "location": location or None,
                "nearby": True,
                "image": img.group(1) if img else None,
                "date": date_iso,
                "miles": None,
                "category": "in yard now",
                "searchUrl": url,
            }
        )
    return {"results": results, "errors": []}


def search_links(params: dict) -> list[dict]:
    veh = params["vehicle"]
    if not veh.make:
        return []
    distance = max(params["radius"], 250)
    make_id, model_ids = _ids(veh)
    if make_id is None:
        return []
    make, out = veh.make.title(), []
    if len(model_ids) == 1:
        out.append({"group": "Junkyard inventories", "label": f"Row52 — {make} {veh.model.title()} only (Pick-n-Pull)",
                    "url": _search_url(params["zip"], distance, make_id, model_ids[0])})
    out.append({"group": "Junkyard inventories", "label": f"Row52 — every {make} (Pick-n-Pull)",
                "url": _search_url(params["zip"], distance, make_id, None)})
    return out
