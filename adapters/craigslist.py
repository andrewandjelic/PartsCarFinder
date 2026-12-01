"""Craigslist adapter.

Primary path: the JSON search API at sapi.craigslist.org (apiVersion 8) that
backs the craigslist web client. Plain GET, no auth. Items are delta/positional
encoded arrays decoded against the response's own `decode` block.
The postal code decides the results; the nearest site (geo.craigslist_area)
only sets links and which rows count as local.
Fallback path: that site's server-rendered /search page, which contains
<li class="cl-static-search-result"> blocks (title/url/price/location).
Both verified live 2026-08-19.
"""
from __future__ import annotations

import html as html_mod
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from .geo import craigslist_area
from .http_util import get


CATEGORIES = [
    ("cta", "cars+trucks"),
    ("pta", "auto parts"),
]


# ---------- sapi (primary) ----------
def _sapi_url(area_id: int, cat: str, query: str, zip_code: str, radius: int, offset: int = 0) -> str:
    return (
        f"https://sapi.craigslist.org/web/v8/postings/search/full"
        f"?batch={area_id}-{offset}-360-0-0&cc=US&lang=en"
        f"&query={quote(query)}&searchPath={cat}"
        f"&postal={quote(zip_code)}&search_distance={radius}&sort=date"
    )


def _human_url(host: str | None, label: str, query: str, zip_code: str, radius: int) -> str:
    cat = "cta" if label == "cars+trucks" else "pta"
    return (
        f"https://{host or 'geo'}.craigslist.org/search/{cat}"
        f"?postal={zip_code}&search_distance={radius}&query={quote(query)}"
    )


def _decode_items(payload: dict, label: str, search_url: str, area_id: int) -> list[dict]:
    data = payload.get("data", {})
    decode = data.get("decode", {})
    min_id = decode.get("minPostingId", 0)
    min_date = decode.get("minPostedDate", 0)
    locations = decode.get("locations", [])
    loc_descs = decode.get("locationDescriptions", [])

    results = []
    for item in data.get("items", []):
        if not isinstance(item, list) or len(item) < 6:
            continue
        # positional slots 0-5; -1 placeholders appear, so type-check everything
        pid = min_id + item[0] if isinstance(item[0], int) else None
        posted = min_date + item[1] if isinstance(item[1], int) and item[1] >= 0 else None
        price_int = item[3] if isinstance(item[3], int) and item[3] >= 0 else None

        title = item[-1] if isinstance(item[-1], str) else None
        slug = token = price_str = None
        images: list[str] = []
        odometer = None
        loc_str = next(
            (el for el in item if isinstance(el, str) and re.match(r"^\d+:\d+~", el)), None
        )
        for el in item:
            if isinstance(el, list) and el:
                tag = el[0]
                if tag == 4:
                    images = [s[2:] for s in el[1:] if isinstance(s, str) and s.startswith("3:")]
                elif tag == 6 and len(el) > 1:
                    slug = el[1]
                elif tag == 9 and len(el) > 1 and isinstance(el[1], int):
                    odometer = el[1]
                elif tag == 10 and len(el) > 1:
                    price_str = el[1]
                elif tag == 13 and len(el) > 1:
                    token = el[1]

        if not (title and slug and token):
            continue

        location = nearby = lat = lon = None
        if loc_str:
            parts = loc_str.split("~")
            try:
                loc_idx, desc_idx = (int(x) for x in parts[0].split(":"))
                if 0 <= desc_idx < len(loc_descs):
                    location = loc_descs[desc_idx]
                if 0 <= loc_idx < len(locations) and isinstance(locations[loc_idx], list):
                    nearby = locations[loc_idx][0] != area_id
            except (ValueError, IndexError):
                pass
            try:
                lat, lon = float(parts[1]), float(parts[2])
            except (ValueError, IndexError):
                pass

        price = price_str or (f"${price_int:,}" if price_int is not None else None)
        results.append(
            {
                "source": "craigslist",
                "sourceLabel": f"Craigslist ({label})",
                "id": f"cl-{pid}" if pid else None,
                "title": title,
                "url": f"https://www.craigslist.org/view/d/{slug}/{token}",
                "price": price,
                "location": location,
                "nearby": bool(nearby),
                "lat": lat,
                "lon": lon,
                "image": f"https://images.craigslist.org/{images[0]}_600x450.jpg" if images else None,
                "date": time.strftime("%Y-%m-%d", time.localtime(posted)) if posted else None,
                "miles": odometer,
                "category": label,
                "searchUrl": search_url,
            }
        )
    return results


def _fetch_sapi(area: dict, cat: str, label: str, query: str, zip_code: str, radius: int) -> list[dict]:
    raw = get(_sapi_url(area["id"], cat, query, zip_code, radius))
    payload = json.loads(raw)
    errs = payload.get("errors") or []
    if errs:
        raise RuntimeError(f"sapi error: {errs[0]}")
    return _decode_items(payload, label, _human_url(area["host"], label, query, zip_code, radius), area["id"])


# ---------- static HTML page (fallback) ----------
_BLOCK_RE = re.compile(
    r'<li class="cl-static-search-result"[^>]*title="([^"]*)"([\s\S]*?)</li>'
)
_HREF_RE = re.compile(r'<a href="([^"]+)"')
_PRICE_RE = re.compile(r'<div class="price">([^<]*)</div>')
_LOC_RE = re.compile(r'<div class="location">([^<]*)</div>')


def _fetch_static(area: dict, cat: str, label: str, query: str, zip_code: str, radius: int) -> list[dict]:
    url = _human_url(area["host"], label, query, zip_code, radius)
    page = get(url)
    results = []
    for m in _BLOCK_RE.finditer(page):
        block = m.group(2)
        href = _HREF_RE.search(block)
        if not href:
            continue
        price = _PRICE_RE.search(block)
        loc = _LOC_RE.search(block)
        results.append(
            {
                "source": "craigslist",
                "sourceLabel": f"Craigslist ({label})",
                "id": None,
                "title": html_mod.unescape(m.group(1).strip()),
                "url": href.group(1),
                "price": html_mod.unescape(price.group(1).strip()) if price else None,
                "location": html_mod.unescape(loc.group(1).strip()) if loc else None,
                "nearby": None,
                "image": None,
                "date": None,
                "miles": None,
                "category": label,
                "searchUrl": url,
            }
        )
    return results


def _fetch_category(area: dict, cat: str, label: str, query: str, zip_code: str, radius: int) -> tuple[list[dict], list[str]]:
    errors = []
    try:
        return _fetch_sapi(area, cat, label, query, zip_code, radius), errors
    except Exception as exc:  # noqa: BLE001 — fall back to the static page
        errors.append(f"craigslist {cat} api failed ({exc}); used static page fallback")
    try:
        return _fetch_static(area, cat, label, query, zip_code, radius), errors
    except Exception as exc:  # noqa: BLE001
        errors.append(f"craigslist {cat} static fallback failed: {exc}")
        return [], errors


def search(params: dict) -> dict:
    query = params.get("cl_query") or params["query"]
    zip_code, radius = params["zip"], params["radius"]
    area = craigslist_area(params["home"])
    results, errors, seen = [], [], set()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(_fetch_category, area, cat, label, query, zip_code, radius)
            for cat, label in CATEGORIES
        ]
        for fut in futures:
            cat_results, cat_errors = fut.result()
            errors.extend(cat_errors)
            for r in cat_results:
                key = r["id"] or r["url"]
                if key in seen:
                    continue
                seen.add(key)
                results.append(r)
    return {"results": results, "errors": errors}


def search_links(params: dict) -> list[dict]:
    query = params.get("cl_query") or params["query"]
    host = craigslist_area(params["home"])["host"]
    return [
        {
            "group": "Craigslist",
            "label": f"Craigslist {label}",
            "url": _human_url(host, label, query, params["zip"], params["radius"]),
        }
        for _cat, label in CATEGORIES
    ]
