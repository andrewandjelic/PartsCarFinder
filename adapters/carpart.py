"""Car-Part.com adapter — full-service recycler inventory (aggregator).

Car-Part searches hundreds of member yards' inventories. A yard listing a
Discovery engine has (or had) a Discovery carcass — this is the best signal
for which full-service yards nearby actually hold Disco donor stock.

Access pattern (verified live 2026-08-19): GET the homepage first to collect
session cookies, then POST the search form with those cookies + Referer.
A bare POST gets a Cloudflare challenge. Results are legacy table HTML.

Since 2026-09 the whole site sits behind Cloudflare's "verify you are human"
check for non-browser clients (403 + cf-mitigated: challenge). We don't try to
get past it: the search reports it plainly and the dashboard's Car-Part deep
links + "Grab Car-Part" bookmarklet bring the rows over from the user's own
browser. The live path stays in case the wall comes down again.

Only runs for Discovery-family queries — the model bucket is hardcoded to
'LandRover Discovery (2004 Down)'. Two searches cover both D1 engine eras
(1995 = 3.9/14CUX, 1997 = 4.0/GEMS).
"""
from __future__ import annotations

import html as html_mod
import http.cookiejar
import re
import urllib.error
import urllib.parse
import urllib.request

from .http_util import UA

WALLED = (
    "car-part.com is behind Cloudflare's 'verify you are human' check — open a "
    "Car-Part link below in your browser, then use the 📥 Grab Car-Part bookmarklet"
)

MODEL = "LandRover Discovery (2004 Down)"
PART = "Engine"
YEARS = ["1995", "1997"]  # one search per D1 engine era

_ROW_RE = re.compile(
    r"<tr><td>(\d{4})<br>([^<]*)<br>([^<]*)</td>"  # year, part, model
    r"<td>([\s\S]*?)</td>"                          # description cell
    r"<td align=right>([^<]*)</td>"                 # miles
    r"<td align=center>([^<]*)</td>"                # grade
    r"<td[^>]*>([^<]*)</td>"                        # stock#
    r"<td align=center>(\$[^<]*)</td>"              # price
    r"<td>([\s\S]*?)</td>"                          # seller cell
    r"<td align=center nowrap>(\d+)</td></tr>"      # distance (mi)
)
_SELLER_RE = re.compile(r"<A HREF=\"([^\"]+)\"[^>]*>([^<]+)</A>", re.IGNORECASE)
_CITY_RE = re.compile(r"USA-([A-Z]{2})\(([^)]+)\)")
_PHONE_RE = re.compile(r"(?:1-)?\d{3}-\d{3}-\d{4}")
_IMG_RE = re.compile(r'src="(https://wsimgky[^"]+)"')
_TAG_RE = re.compile(r"<[^>]+>")


def _clean_desc(cell: str) -> str:
    cell = re.sub(r"<div[^>]*>[\s\S]*?</div>", "", cell)  # strip CO2e blurb
    text = _TAG_RE.sub(" ", cell)
    return html_mod.unescape(re.sub(r"\s+", " ", text)).strip()


def _run_search(opener, year: str, home) -> list[dict]:
    form = {
        "userDate": year,
        "userDate2": "Ending Year",
        "userModel": MODEL,
        "userPart": PART,
        "userLocation": home.state_name,
        "userPreference": "zip",
        "userZip": home.zip,
        "userPage": "1",
        "userInterchange": "None",
        "userSearch": "int",
    }
    req = urllib.request.Request(
        "https://www.car-part.com/cgi-bin/search.cgi",
        data=urllib.parse.urlencode(form).encode(),
        headers={
            "User-Agent": UA,
            "Referer": "https://www.car-part.com/",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    try:
        with opener.open(req, timeout=35) as resp:
            page = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.headers.get("cf-mitigated") == "challenge":
            raise RuntimeError(WALLED) from exc
        raise
    if "Just a moment" in page or "challenge-platform" in page:
        raise RuntimeError(WALLED)

    rows = []
    for m in _ROW_RE.finditer(page):
        year_r, part, model, desc_cell, miles, grade, stock, price, seller_cell, dist = m.groups()
        seller = _SELLER_RE.search(seller_cell)
        city = _CITY_RE.search(seller_cell)
        phones = _PHONE_RE.findall(seller_cell)
        img = _IMG_RE.search(desc_cell)
        desc = _clean_desc(desc_cell)
        seller_name = html_mod.unescape(seller.group(2).strip()) if seller else "unknown yard"
        rows.append(
            {
                "source": "carpart",
                "sourceLabel": "Car-Part.com (yard stock)",
                "id": f"cp-{stock.strip()}-{seller_name[:20]}",
                "title": f"{year_r} {html_mod.unescape(model.strip())} {part.strip()}"
                + (f" — {desc}" if desc else ""),
                "url": seller.group(1) if seller else "https://www.car-part.com/",
                "price": price.strip() if price.strip() != "$Call" else "$ Call",
                "location": (f"{city.group(2)}, {city.group(1)}" if city else home.state)
                + f" · {dist} mi · {seller_name}"
                + (f" · {phones[0]}" if phones else ""),
                "nearby": int(dist) > 120,
                "distanceMi": int(dist),
                "image": img.group(1) if img else None,
                "date": None,
                "miles": int(miles.replace(",", "")) if miles.strip().replace(",", "").isdigit() else None,
                "category": "yard stock",
                "searchUrl": "https://www.car-part.com/",
            }
        )
    return rows


def search(params: dict) -> dict:
    veh = params["vehicle"]
    if not (veh.is_land_rover and veh.model == "discovery"):
        return {"results": [], "errors": []}  # model bucket only fits Discovery searches

    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [("User-Agent", UA)]
    results, errors, seen = [], [], set()
    try:
        with opener.open("https://www.car-part.com/", timeout=25) as resp:
            resp.read()
        for year in YEARS:
            try:
                for r in _run_search(opener, year, params["home"]):
                    if r["id"] in seen:
                        continue
                    seen.add(r["id"])
                    results.append(r)
            except Exception as exc:  # noqa: BLE001 — one year failing shouldn't kill the other
                if str(exc) == WALLED:
                    errors.append(WALLED)
                    break  # the other year would hit the same wall
                errors.append(f"car-part {year}: {exc}")
    except urllib.error.HTTPError as exc:
        walled = exc.headers.get("cf-mitigated") == "challenge"
        errors.append(WALLED if walled else f"car-part session: {exc}")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"car-part session: {exc}")
    return {"results": results, "errors": errors}
