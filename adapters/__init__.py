"""National sources — each follows the user's ZIP. Local yards live in regions/.

Each live adapter module exposes:
    search(params) -> {"results": [...], "errors": [...]}
where params = {"query", "cl_query", "zip", "radius", "vehicle", "home"}
(vehicle.Vehicle and geo.Home). Link providers expose:
    search_links(params) -> [{"group", "label", "url"}, ...]
"open" sources are plain public pages, so the daily alert check uses them too.
"""
from . import carpart, craigslist, ebay, links, offerup, pyp, row52

ADAPTERS = [
    {"id": "craigslist", "label": "Craigslist", "kind": "live", "open": True, "search": craigslist.search},
    {"id": "offerup", "label": "OfferUp", "kind": "live", "open": True, "search": offerup.search},
    {"id": "ebay", "label": "eBay Motors", "kind": "live", "search": ebay.search},
    {"id": "row52", "label": "Row52 (Pick-n-Pull)", "kind": "live", "open": True, "search": row52.search},
    {"id": "pyp", "label": "LKQ Pick Your Part", "kind": "live", "search": pyp.search},
    {"id": "carpart", "label": "Car-Part.com", "kind": "live", "search": carpart.search},
]

LINK_PROVIDERS = [
    craigslist.search_links,
    offerup.search_links,
    row52.search_links,
    pyp.search_links,
    links.search_links,
]
