"""Wrench A Part adapter — 6 Central TX self-service yards, first-party JSON API.

api.wrenchapart.com/v1/vehicles is open JSON (no auth, verified live
2026-08-19). The makeId comes from /v1/makes. One fetch for the whole make,
filtered client-side (the server takes a single modelId only).
Records carry VIN (=> Series I/II), stockNumber, dateAdded, row + GPS, photo.
Vehicle deep link: wrenchapart.com/vehicle-info/{VIN}.
"""
from __future__ import annotations

import json

from adapters.http_util import get, vin_series
from adapters.vehicle import cached_json

YARDS = {
    2: "Wrench A Part Austin (Del Valle)",
    9: "Primo Wrench A Part (Del Valle)",
    4: "Budget Wrench A Part (Belton)",
    5: "Wrench A Part San Antonio",
    10: "Wrench A Part Roosevelt (SA)",
    8: "Wrench A Part Holland",
    3: "Wrench A Part Lubbock",
}
# for records without their own row GPS
YARD_AT = {2: (30.1666, -97.6178), 9: (30.1666, -97.6178), 4: (31.0560, -97.4642),
           5: (29.4241, -98.4936), 10: (29.4241, -98.4936), 8: (30.8785, -97.4028)}
CENTRAL_TX_YARDS = {2, 9, 4, 5, 10, 8}  # everything but Lubbock


def search(params: dict) -> dict:
    veh = params["vehicle"]
    if not veh.make:
        return {"results": [], "errors": []}
    try:
        makes = cached_json("wap_makes", "https://api.wrenchapart.com/v1/makes")
        make_id = next((m["id"] for m in makes if m["name"].upper() == veh.make), None)
        if make_id is None:
            return {"results": [], "errors": []}  # not a make they stock
        url = f"https://api.wrenchapart.com/v1/vehicles?makeId={make_id}"
        vehicles = json.loads(get(url, headers={"Accept": "application/json"}))
    except Exception as exc:  # noqa: BLE001
        return {"results": [], "errors": [f"wrenchapart: {exc}"]}

    results = []
    for v in vehicles:
        if not isinstance(v, dict) or v.get("yard") not in CENTRAL_TX_YARDS:
            continue
        model_name = ((v.get("model") or {}).get("name") or "").upper()
        if not veh.matches_model(model_name):
            continue
        vin = v.get("vin") or ""
        series = vin_series(vin)
        title = f"{v.get('modelYear', '?')} {veh.make} {model_name}".title()
        if series:
            title += f" — {series}"
        row_obj = v.get("row") or {}
        row = row_obj.get("id")
        location = YARDS.get(v.get("yard"), f"yard {v.get('yard')}")
        if row:
            location += f" · Row {row}"
        date = (v.get("dateAdded") or "")[:10] or None
        results.append(
            {
                "source": "wrenchapart",
                "sourceLabel": "Wrench A Part",
                "id": f"wap-{v.get('stockNumber') or vin}",
                "vin": vin or None,
                "title": title,
                "url": f"https://wrenchapart.com/vehicle-info/{vin}" if vin
                       else "https://wrenchapart.com/vehicle-search",
                "price": None,  # u-pull: flat per-part pricing
                "location": location,
                "nearby": v.get("yard") not in (2, 9),
                "lat": row_obj.get("latitude") or YARD_AT[v["yard"]][0],
                "lon": row_obj.get("longitude") or YARD_AT[v["yard"]][1],
                "image": v.get("photo"),
                "date": date,
                "miles": None,
                "category": "in yard now",
                "searchUrl": "https://wrenchapart.com/vehicle-search",
            }
        )
    return {"results": results, "errors": []}
