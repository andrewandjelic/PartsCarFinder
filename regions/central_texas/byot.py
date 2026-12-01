"""BYOT Auto Parts adapter — Waco + Bryan/College Station self-service yards.

Open JSON API at api.byotautoparts.com (no auth, verified live 2026-08-19).
Quirks: `year` is required (empty result without it), and the Discovery 1/2
era (1996-2004) lives under the literal model bucket "LAND ROVER"
(newer models get real names: LR3, DISCOVERY SPORT, ...).
So a Discovery search is a small concurrent sweep: 2 yards x 9 era-years of
~100-byte responses, cached 5 minutes upstream. Other cars need a year
range (up to 12 years) to keep the request count honest.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from adapters.http_util import get, vin_series
from adapters.vehicle import cached_json

YARDS = {
    "1123": "BYOT Waco (Elm Mott)",
    "1183": "BYOT Bryan/College Station",
}
YARD_AT = {"1123": (31.6810, -97.0989), "1183": (30.6744, -96.3700)}
MAX_YEARS = 12  # one request per yard per year per model — keep it polite
ERA_YEARS = range(1996, 2005)  # the "LAND ROVER" model bucket = Discovery 1/2 era
_HEADERS = {
    "Accept": "application/json",
    "Origin": "https://www.byotautoparts.com",
    "Referer": "https://www.byotautoparts.com/",
}


def _fetch(location: str, year: int, make: str = "LAND ROVER", model: str = "LAND ROVER") -> list[dict]:
    url = (
        f"https://api.byotautoparts.com/search/vehicles?location={location}"
        f"&year={year}&make={quote(make)}&model={quote(model)}&source=website"
    )
    payload = json.loads(get(url, headers=_HEADERS))
    out = []
    for v in (payload.get("data") or {}).get("availableVehicles") or []:
        vin = v.get("VIN") or ""
        series = vin_series(vin)
        if make == model == "LAND ROVER":
            title = f"{v.get('Year', '?')} Land Rover" + (
                f" Discovery — {series}" if series else " (Discovery-era)"
            )
        else:
            name = model.title() if model.upper().startswith(make) else f"{make} {model}".title()
            title = f"{v.get('Year', '?')} {name}"
        location_str = YARDS.get(location, f"BYOT {location}")
        if v.get("YardRow"):
            location_str += f" · Row {v['YardRow']}"
        if v.get("Reference"):
            location_str += f" · {v['Reference']}"
        images = v.get("images") or []
        out.append(
            {
                "source": "byot",
                "sourceLabel": "BYOT Auto Parts",
                "id": f"byot-{v.get('StockId') or vin}",
                "vin": vin or None,
                "title": title,
                "url": "https://www.byotautoparts.com/locations/"
                + ("waco" if location == "1123" else "bryan-college-station")
                + f"/inventory/#{vin or v.get('StockId') or ''}",  # no per-car page; keeps star/hide per car
                "price": None,
                "location": location_str,
                "lat": YARD_AT[location][0],
                "lon": YARD_AT[location][1],
                "nearby": True,
                "image": images[0] if images else None,
                "date": (v.get("YardDtTm") or "")[:10] or None,
                "miles": None,
                "category": "in yard now",
                "searchUrl": "https://www.byotautoparts.com/locations/waco/inventory/",
            }
        )
    return out


def _models(year: int, make: str) -> list[str]:
    try:
        return cached_json(
            f"byot_{year}_{make}",
            f"https://api.byotautoparts.com/search/models?location=1123&year={year}&make={quote(make)}",
            _HEADERS)
    except Exception:  # noqa: BLE001 — one year's list failing just skips that year
        return []


def search(params: dict) -> dict:
    veh = params["vehicle"]
    if not veh.make or not veh.model:
        return {"results": [], "errors": []}

    results, errors = [], []
    if veh.is_land_rover and veh.model == "discovery":
        jobs = [(loc, yr) for loc in YARDS for yr in ERA_YEARS
                if not veh.years or veh.years[0] <= yr <= veh.years[1]]
    elif veh.is_land_rover and veh.model == "defender":
        return {"results": [], "errors": []}  # no Defender bucket
    else:
        lo, hi = veh.years or (0, 9999)
        if hi - lo >= MAX_YEARS:
            return {"results": [], "errors": [
                f"BYOT is searched year by year — set a range of {MAX_YEARS} years or less to include it"]}
        with ThreadPoolExecutor(max_workers=4) as pool:
            lists = list(pool.map(lambda yr: (yr, _models(yr, veh.make)), range(lo, hi + 1)))
        jobs = [(loc, yr, veh.make, m) for yr, ms in lists for m in ms if veh.matches_model(m) for loc in YARDS]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_fetch, *job): job[:2] for job in jobs}
        for fut, (loc, yr) in futures.items():
            try:
                results.extend(fut.result())
            except Exception as exc:  # noqa: BLE001 — one year failing is fine
                errors.append(f"byot {YARDS[loc]} {yr}: {exc}")
    # the API answers with interchangeable years too, so a sweep repeats cars
    results = list({r["id"]: r for r in results}.values())
    # a burst of identical failures means the API is down — collapse the noise
    if len(errors) > 3:
        errors = errors[:1] + [f"(+{len(errors) - 1} similar byot errors)"]
    return {"results": results, "errors": errors}
