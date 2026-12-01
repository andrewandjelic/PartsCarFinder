"""Deep-link provider for login-walled / bot-walled / hard-to-use sites.

Every link lands directly on pre-filled results — no forms to fight.
Car-Part.com's ancient form actually accepts GET URLs once you know the
Hollander-style dbPart codes (harvested live 2026-08-20); Engine links land
straight on results, other parts land on a one-click interchange-choice page.
Since 2026-09 Car-Part shows a Cloudflare check first — the browser passes it,
then the "Grab Car-Part" bookmarklet imports the table.
FB radius is KILOMETERS. eBay silently ignores its radius without _fspt=1.
"""
from __future__ import annotations

from urllib.parse import quote, urlencode

from .geo import fb_path

# Car-Part.com codes, harvested from live searches (Hollander-stable).
CARPART_MODEL = "LandRover Discovery (2004 Down)"
CARPART_DB_MODEL = "42.1.1.1"
CARPART_PARTS = [
    # label, userPart form string, dbPart, userDate
    ("Engine — ’95 (3.9 era)", "Engine", "300.1", "1995"),
    ("Engine — ’97 (4.0 era)", "Engine", "300.1", "1997"),
    ("Transmission", "Transmission", "400.1", "1997"),
    ("Transfer case (LT230)", "Transfer Case", "412.1", "1997"),
    ("Front axle assy", "Axle Assy Fr (4WD w. Housing)", "434.1", "1997"),
    ("Rear axle assy", "Axle Assy Rear (w. Housing)", "435.1", "1997"),
    ("Front door", "Door Front (see also Door Shell, Front)", "120.1", "1997"),
    ("Hood", "Hood", "117.1", "1997"),
]


def _carpart_url(user_part: str, db_part: str, year: str, home) -> str:
    return "https://www.car-part.com/cgi-bin/search.cgi?" + urlencode({
        "userDate": year, "userDate2": "Ending Year",
        "userModel": CARPART_MODEL, "userPart": user_part,
        "userLocation": home.state_name, "userPreference": "zip", "userZip": home.zip,
        "userPage": "1", "userInterchange": "None", "userSearch": "int",
        "dbModel": CARPART_DB_MODEL, "dbPart": db_part,
    })


def _ebay_radius(radius_mi: int) -> int:
    return min((d for d in (10, 25, 50, 75, 100, 200) if d >= radius_mi), default=200)


def ebay_url(query: str, zip_code: str, radius_mi: int) -> str:
    """eBay Motors for-parts search — radius silently ignored without _fspt=1."""
    return (
        f"https://www.ebay.com/sch/i.html?_nkw={quote(query)}&_sacat=6001"
        "&LH_ItemCondition=7000" + f"&_stpos={quote(zip_code)}&_fspt=1"
        f"&_sadis={_ebay_radius(radius_mi)}&LH_PrefLoc=99&LH_LPickup=1&_sop=10"
    )


def search_links(params: dict) -> list[dict]:
    q = quote(params["query"])
    zip_code, home = params["zip"], params["home"]
    fb = fb_path(home)
    radius_km = round(params["radius"] * 1.609)  # FB's radius param is KILOMETERS
    veh = params["vehicle"]
    is_disco = veh.is_land_rover and veh.model == "discovery"

    fb_base = (
        f"https://www.facebook.com/marketplace/{fb}/search?query={q}"
        f"&radius={radius_km}&sortBy=creation_time_descend&exact=false"
    )
    links = [
        # --- Facebook Marketplace (login required; radius in km) ---
        {"group": "Facebook Marketplace", "label": "FB search — newest first",
         "url": fb_base},
        {"group": "Facebook Marketplace", "label": "FB — last 7 days, local pickup",
         "url": fb_base + "&daysSinceListed=7&deliveryMethod=local_pick_up"},
        {"group": "Facebook Marketplace", "label": "FB — last 24 hours",
         "url": fb_base + "&daysSinceListed=1"},
        {"group": "Facebook Marketplace", "label": "FB vehicles category",
         "url": "https://www.facebook.com/marketplace/" + ("" if fb == "category" else f"{fb}/") + "vehicles?sortBy=creation_time_descend"},

        # --- eBay Motors (searched live when eBay lets us through; link as fallback) ---
        {"group": "eBay Motors", "label": f"eBay — for-parts within {_ebay_radius(params['radius'])} mi",
         "url": ebay_url(params["query"], zip_code, params["radius"])},

        # --- any yards the app doesn't search itself ---
        {"group": "Junkyard inventories", "label": f"Map — salvage yards near {home.label}",
         "url": "https://www.google.com/maps/search/auto+salvage+yard/@" + f"{home.lat:.2f},{home.lon:.2f},10z"},

        # --- Salvage auctions (parts-grade cars surface here first) ---
        {"group": "Salvage auctions", "label": "Copart — lot search",
         "url": f"https://www.copart.com/lotSearchResults/?free=true&query={q}"},
        {"group": "Salvage auctions", "label": "IAA — vehicle search",
         "url": f"https://www.iaai.com/Search?searchKeyword={q}"},
    ]
    if veh.is_land_rover:  # enthusiast classifieds (low volume, high signal)
        links += [
            {"group": "Enthusiast classifieds", "label": "Discoweb for-sale (site search)",
             "url": f"https://www.google.com/search?q=site%3Adiscoweb.org+for+sale+{q}"},
            {"group": "Enthusiast classifieds", "label": "Expedition Portal classifieds (site search)",
             "url": f"https://www.google.com/search?q=site%3Aexpeditionportal.com+for+sale+{q}"},
        ]

    if is_disco:
        carpart_links = [
            {"group": "Car-Part.com — exact searches (" + home.state + ", sorted by distance)",
             "label": label,
             "url": _carpart_url(user_part, db_part, year, home)}
            for label, user_part, db_part, year in CARPART_PARTS
        ]
    else:
        carpart_links = [
            {"group": "Car-Part.com — exact searches (" + home.state + ", sorted by distance)",
             "label": "Car-Part.com search form",
             "url": "https://www.car-part.com/"}
        ]
    return carpart_links + links
