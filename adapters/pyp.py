"""LKQ Pick Your Part adapter — live u-pull inventory via browser-accurate TLS.

pyp.com sits behind Cloudflare's passive fingerprint wall: any client whose
TLS/HTTP2 fingerprint isn't a real browser's gets 403, even from the home IP
with a perfect User-Agent. curl_cffi (optional: `pip install curl_cffi`)
speaks Chrome's exact fingerprint and passes cleanly — verified 2026-09-27,
full inventory served on repeat requests.

The plain inventory page paginates at 25 vehicles, so we use their own
`?search=<make> <model>` (matches their inventory across pages; first 25 rows
per yard) and re-check the model here. Each row's `pypvi_ymm` anchor carries a canonical
per-vehicle URL with the VIN — that VIN decides the Series I/II badge and
makes every result unique for star/hide tracking. Yards: the
nearest few to the user's ZIP, from the chain's own list. Without curl_cffi, or on a 403,
the adapter reports the wall and the PYP deep links + "Grab PYP inventory"
bookmarklet stay the fallback.
"""
from __future__ import annotations

import html as html_mod
import json
import re
from urllib.parse import quote_plus

from .http_util import BotWallError, browser_get, vin_series
from .vehicle import cached_json

WALLED = (
    "pyp.com is behind a browser fingerprint check — run `pip install curl_cffi`"
    " to search it live, or open the PYP links below and use the"
    " 📥 Grab PYP inventory bookmarklet"
)

MAX_YARDS, MIN_REACH = 6, 175  # nearest yards searched; miles looked when the radius is smaller


def _locations() -> list[dict]:
    """All of the chain's yards, from the list embedded in its inventory page."""
    def fetch():
        page = browser_get("https://www.pyp.com/inventory/")
        raw = json.JSONDecoder().raw_decode(page, page.index("_locationList=") + len("_locationList="))[0]
        out = []
        for y in raw:
            m = re.search(r"/inventory/([a-z0-9-]+)/", (y.get("Urls") or {}).get("Inventory") or "")
            if m and y.get("Lat"):
                out.append({"slug": m.group(1), "name": y["DisplayName"], "lat": y["Lat"], "lon": y["Lng"]})
        if not out:
            raise ValueError("pyp yard list is empty")
        return out

    return cached_json("pyp_locations", "", fetch=fetch)


def nearby_yards(params: dict) -> list[dict]:
    home = params["home"]
    reach = max(params["radius"], MIN_REACH)
    yards = _locations()
    near = sorted((home.miles_to(y["lat"], y["lon"]), i) for i, y in enumerate(yards))
    return [yards[i] for d, i in near if d <= reach][:MAX_YARDS]


_ROW_SPLIT = '<div class="pypvi_resultRow" id="'
_YMM_RE = re.compile(r'<a class="pypvi_ymm" href="([^"]+)">([\s\S]*?)</a>')
_PLACE_RES = {
    "section": re.compile(r"<span>Section</span><b>([^<]+)</b>"),
    "row": re.compile(r"<span>Row</span><b>([^<]+)</b>"),
    "space": re.compile(r"<span>Space</span><b>([^<]+)</b>"),
}
_VIN_RE = re.compile(r"\b([A-HJ-NPR-Z0-9]{17})\b")
_DATE_RE = re.compile(r'<time datetime="(\d{4})-(\d{2})-(\d{2})')  # vehicle's arrival in the yard
_IMG_RE = re.compile(r'src="(https://cdn\.pypapps\.com/[^"]+)"')


def _parse_yard(slug: str, label: str, lat: float, lon: float, text: str, known_make: str) -> list[dict]:
    url = f"https://www.pyp.com/inventory/{slug}/?search={quote_plus(text.lower())}"
    page = browser_get(url)
    rows = []
    for chunk in page.split(_ROW_SPLIT)[1:]:
        ymm = _YMM_RE.search(chunk)
        if not ymm:
            continue
        href, ymm_text = ymm.groups()
        words = re.sub(
            r"\s+",
            " ",
            html_mod.unescape(re.sub(r"<[^>]+>", " ", ymm_text).replace("&nbsp;", " ")),
        ).strip()
        # "TOYOTA LAND CRUISER" — only the make's own name says where it ends
        ymm_m = re.match(rf"(\d{{4}})\s+({re.escape(known_make)})\s+(.+)$", words, re.I)
        if not ymm_m:
            continue
        year, make, model = (g.strip() for g in ymm_m.groups())
        vin_m = _VIN_RE.search(href) or _VIN_RE.search(chunk)
        place = {k: (rx.search(chunk).group(1).strip() if rx.search(chunk) else None) for k, rx in _PLACE_RES.items()}
        date_m = _DATE_RE.search(chunk)
        img = _IMG_RE.search(chunk)
        series = vin_series(vin_m.group(1)) if vin_m else None
        title = " ".join(filter(None, [year, make.title(), model.title()]))
        if series:
            title += f" — {series}"
        date_iso = None
        if date_m:
            date_iso = f"{date_m.group(1)}-{date_m.group(2)}-{date_m.group(3)}"
        location = label
        if place["section"]:
            location += f" · Section {place['section']}"
        if place["row"]:
            location += f" · Row {place['row']}"
        rows.append(
            {
                "source": "pyp",
                "sourceLabel": "LKQ Pick Your Part",
                "id": f"pyp-{slug}-{vin_m.group(1) if vin_m else chunk[:chunk.index(chr(34))]}",
                "title": title,
                "_model": model,
                "url": "https://www.pyp.com" + href,
                "price": None,  # u-pull: flat per-part pricing at the yard
                "location": location,
                "lat": lat,
                "lon": lon,
                "nearby": False,
                "image": img.group(1) if img else None,
                "date": date_iso,
                "vin": vin_m.group(1) if vin_m else None,
                "category": "in yard now",
                "searchUrl": url,
            }
        )
    return rows


def search(params: dict) -> dict:
    veh = params["vehicle"]
    if not veh.make:
        return {"results": [], "errors": []}
    # their search matches words exactly, so "f150" misses F-150: try the
    # catalog spelling first, then the typed one
    if veh.is_land_rover or not veh.model:
        queries = [veh.make]
    else:
        queries = [f"{veh.make} {m}" for m in veh.catalog_spellings()]

    try:
        near = nearby_yards(params)
    except BotWallError:
        return {"results": [], "errors": [WALLED]}
    results, errors = [], []
    for y in near:
        slug, label, lat, lon = y["slug"], f"LKQ PYP {y['name']}", y["lat"], y["lon"]
        rows = []
        try:
            for q in queries:
                rows = _parse_yard(slug, label, lat, lon, q, veh.make)
                if rows:
                    break
        except BotWallError:
            errors.append(WALLED)  # one yard failing = all four would
            break
        except Exception as exc:  # noqa: BLE001 — one dead yard shouldn't kill the rest
            errors.append(f"pyp {label}: {exc}")
            continue
        results.extend(r for r in rows if veh.matches_model(r.pop("_model")))
    return {"results": results, "errors": errors}


def search_links(params: dict) -> list[dict]:
    q = quote_plus(params["query"])
    group = "LKQ Pick Your Part"
    try:
        near = nearby_yards(params)
    except Exception:  # noqa: BLE001 — no yard list without curl_cffi; their page has a picker
        return [{"group": group, "label": "PYP — choose a yard", "url": "https://www.pyp.com/inventory/"}]
    return [{"group": group, "label": f"PYP {y['name']} — search",
             "url": f"https://www.pyp.com/inventory/{y['slug']}/?search={q}"} for y in near] + [
            {"group": group, "label": f"PYP {y['name']} — newest arrivals",
             "url": f"https://www.pyp.com/inventory/{y['slug']}/"} for y in near[:1]]
