"""Austin, San Antonio, Waco, Bryan and Houston yards."""
from urllib.parse import quote_plus

from . import byot, picknpullsa, wrenchapart

NAME = "Central Texas"
CENTER = (30.2672, -97.7431)
RADIUS = 200

ADAPTERS = [
    {"id": "wrenchapart", "label": "Wrench A Part", "kind": "live", "open": True, "search": wrenchapart.search},
    {"id": "picknpullsa", "label": "Pick-N-Pull SA", "kind": "live", "open": True, "search": picknpullsa.search},
    {"id": "byot", "label": "BYOT Auto Parts", "kind": "live", "open": True, "search": byot.search},
]


def search_links(params: dict) -> list[dict]:
    make = params["vehicle"].make or ""
    return [
        {"group": "Junkyard inventories", "label": "Wrench A Part — all-yards search",
         "url": "https://wrenchapart.com/vehicle-search"},
        {"group": "Junkyard inventories", "label": "Wrench A Part Austin — newest arrivals",
         "url": "https://wrenchapart.com/recent-arrivals-in-austin"},
        {"group": "Junkyard inventories",
         "label": f"Pick-N-Pull SA — every {make.title()}" if make else "Pick-N-Pull SA — inventory",
         "url": "https://www.picknpullsa.com/inventory" + (f"?make={quote_plus(make)}" if make else "")},
        {"group": "Junkyard inventories", "label": "BYOT Waco inventory",
         "url": "https://www.byotautoparts.com/locations/waco/inventory/"},
    ]
