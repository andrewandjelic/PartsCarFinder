"""OfferUp adapter.

OfferUp search pages are server-rendered and return HTTP 200 to a plain GET
with a browser UA. Listing data lives in the <script id="__NEXT_DATA__"> JSON
blob at props.pageProps.searchFeedResponse.looseTiles (50/page).
Verified live 2026-08-19. Radius is in MILES. The location comes from
OfferUp's own ou.location cookie; without it the site uses the caller's IP
address (a location= URL parameter is ignored).
"""
from __future__ import annotations

import json
from urllib.parse import quote

from .http_util import get

_MARKER = '<script id="__NEXT_DATA__" type="application/json">'


def _search_url(query: str, radius: int) -> str:
    return (
        f"https://offerup.com/search?q={quote(query)}"
        f"&radius={min(radius, 250)}"
    )


def search(params: dict) -> dict:
    query, radius = params["query"], params["radius"]
    url = _search_url(query, radius)
    home = params["home"]
    here = {"city": home.city, "state": home.state, "zipCode": home.zip,
            "latitude": home.lat, "longitude": home.lon, "source": "zipcode"}
    html = get(url, headers={"Cookie": "ou.location=" + quote(json.dumps(here))})
    i = html.find(_MARKER)
    if i == -1:
        return {"results": [], "errors": ["offerup: no __NEXT_DATA__ blob (blocked or redesigned)"]}
    j = html.find("</script>", i)
    try:
        blob = json.loads(html[i + len(_MARKER):j])
        tiles = (
            blob.get("props", {})
            .get("pageProps", {})
            .get("searchFeedResponse", {})
            .get("looseTiles", [])
        )
    except (json.JSONDecodeError, AttributeError) as exc:
        return {"results": [], "errors": [f"offerup: parse failed: {exc}"]}

    results = []
    for tile in tiles:
        listing = tile.get("listing") if isinstance(tile, dict) else None
        if not listing or not listing.get("title"):
            continue
        listing_id = listing.get("listingId")
        item_url = listing.get("listingUrl") or (
            f"https://offerup.com/item/detail/{listing_id}" if listing_id else None
        )
        if not item_url:
            continue
        price = listing.get("price")
        try:
            price = f"${float(price):,.0f}" if price not in (None, "", "0") else None
        except (TypeError, ValueError):
            price = str(price)
        image = listing.get("image") or {}
        results.append(
            {
                "source": "offerup",
                "sourceLabel": "OfferUp",
                "id": f"ou-{listing_id}" if listing_id else None,
                "title": listing.get("title"),
                "url": item_url,
                "price": price,
                "location": listing.get("locationName"),
                "nearby": None,
                "image": image.get("url"),
                "date": None,
                "miles": listing.get("vehicleMiles"),
                "category": listing.get("conditionText") or "listing",
                "searchUrl": url,
            }
        )
    return {"results": results, "errors": []}


def search_links(params: dict) -> list[dict]:
    return [
        {
            "group": "OfferUp",
            "label": "OfferUp search",
            "url": _search_url(params["query"], params["radius"]),
        },
        {
            "group": "OfferUp",
            "label": "OfferUp — for-parts condition only",
            "url": _search_url(params["query"], params["radius"]) + "&condition=for-parts",
        },
    ]
