"""Pick-N-Pull San Antonio adapter (independent yard, not the national chain).

/inventory?make=... is server-rendered HTML (plain GET, verified live
2026-08-19): <table class="inv-table"> rows with data-l tagged cells
(Year/Make/Model/Color/Stock #/VIN/Engine/Row/Arrival).
GOTCHA: an unrecognized model param is silently ignored and returns the whole
make — so models only come from the site's own list and rows are re-checked here.
"""
from __future__ import annotations

import html as html_mod
import re
import time
from urllib.parse import quote_plus

from adapters.http_util import get, vin_series

_ROW_RE = re.compile(r"<tr>([\s\S]*?)</tr>")
_CELL_RE = re.compile(r'data-l="([^"]+)"[^>]*>([\s\S]*?)</td>')
_TAG_RE = re.compile(r"<[^>]+>")

BASE_URL = "https://www.picknpullsa.com/inventory?make="
MAX_PAGES = 4


def _cell_text(html: str) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", html)).strip()


def _options(page: str, name: str) -> list[str]:
    m = re.search(rf'<select name="{name}"[\s\S]*?</select>', page)
    return [html_mod.unescape(o) for o in re.findall(r'<option value="([^"]+)"', m.group(0))] if m else []


def _paged(url: str, first: str | None = None) -> list[str]:
    pages = [first or get(url)]
    while len(pages) < MAX_PAGES and f"page={len(pages) + 1}" in pages[-1]:
        pages.append(get(f"{url}&page={len(pages) + 1}"))
    return pages


def _pages(url: str, veh) -> list[str]:
    """Whole make when it fits on a page, else one filtered search per matching model."""
    first = get(url)
    if veh.make not in _options(first, "make"):
        return []
    if "page=2" not in first or not veh.model:
        return _paged(url, first)
    models = [m for m in _options(first, "model") if veh.matches_model(m)][:4]
    return [p for m in models for p in _paged(f"{url}&model={quote_plus(m)}")]


def search(params: dict) -> dict:
    veh = params["vehicle"]
    if not veh.make:
        return {"results": [], "errors": []}
    search_url = BASE_URL + quote_plus(veh.make)
    try:
        pages = _pages(search_url, veh)
    except Exception as exc:  # noqa: BLE001
        return {"results": [], "errors": [f"picknpullsa: {exc}"]}

    results = []
    for row_m in (m for page in pages for m in _ROW_RE.finditer(page)):
        cells = {m.group(1): _cell_text(m.group(2)) for m in _CELL_RE.finditer(row_m.group(1))}
        if "VIN" not in cells or "Make" not in cells:
            continue
        model = cells.get("Model", "")
        # an unknown make is ignored by the site and returns everything
        if cells["Make"].upper() != veh.make or not veh.matches_model(model):
            continue
        vin = cells["VIN"]
        series = vin_series(vin)
        title = f"{cells.get('Year', '?')} {cells.get('Make', '')} {model}".title()
        if series:
            title += f" — {series}"
        date_iso = None
        arrival = cells.get("Arrival", "")
        for fmt in ("%m/%d/%y", "%m/%d/%Y"):
            try:
                date_iso = time.strftime("%Y-%m-%d", time.strptime(arrival, fmt))
                break
            except ValueError:
                continue
        location = "Pick-N-Pull San Antonio"
        if cells.get("Row"):
            location += f" · Row {cells['Row']}"
        if cells.get("Engine"):
            location += f" · {cells['Engine']}"
        results.append(
            {
                "source": "picknpullsa",
                "sourceLabel": "Pick-N-Pull SA",
                "id": f"pnpsa-{cells.get('Stock #') or vin}",
                "vin": vin or None,
                "title": title,
                "url": f"{search_url}#{vin or cells.get('Stock #') or ''}",  # no per-car page; keeps star/hide per car
                "price": None,
                "location": location,
                "lat": 29.4241,
                "lon": -98.4936,
                "nearby": True,
                "image": None,
                "date": date_iso,
                "miles": None,
                "category": "in yard now",
                "searchUrl": search_url,
            }
        )
    return {"results": results, "errors": []}
