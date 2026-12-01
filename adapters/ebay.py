"""eBay Motors adapter — live when eBay lets us through, honest when it doesn't.

eBay runs its own bot wall (not Cloudflare): the "Pardon Our Interruption /
Checking your browser" page, served intermittently once a client's request
cadence looks automated. A single fresh fetch usually passes (verified
2026-09-27 — full results page served, then challenges for the next burst).
When it challenges, the adapter says so and the eBay deep links take over;
nothing here tries to defeat the challenge.

Markup (verified 2026-09-27 against a live SRP): cards are `s-card` list items
with UNQUOTED attributes (eBay's Marko serialization: class=s-card__title),
gated on `data-listingid`; the page also self-reports its count via
`riverItemCount`. The classic `s-item` classes appear on other eBay variants,
so both patterns are parsed and merged. "No exact matches found" is a genuine
zero-result page, NOT an error.
"""
from __future__ import annotations

import html as html_mod
import re

from .http_util import BotWallError, browser_get
from .links import ebay_url

WALLED = (
    "eBay served its 'checking your browser' challenge this run — use the"
    " eBay Motors links below (they open pre-filled searches)"
)

# Modern s-card markup (unquoted attrs: class=s-card__title)
_CARD_START_RE = re.compile(r'<li[^>]*\bdata-listingid=(\d{9,15})')
_TITLE_RE = re.compile(r's-card__title[^>]*>\s*<span[^>]*>([^<]+)')
_SUBTITLE_RE = re.compile(r's-card__subtitle[^>]*>\s*<span[^>]*>([^<]+)')
_PRICE_RE = re.compile(r's-card__price[^>]*>([^<]+)')
_LOC_RE = re.compile(r'<span[^>]*>Located in ([^<]+)</span>')
_IMG_RE = re.compile("src=[\"']?(https://i\\.ebayimg\\.com/images/g/[^\"'\\s>/]+/s-l\\d+\\.webp)")
# href may be unquoted (href=https://...) or quoted
_HREF_RE = re.compile("href=[\"']?(https?://(?:www\\.)?ebay\\.com/itm/(\\d{9,15}))")

# Legacy s-item markup (other eBay variants)
_LI_RE = re.compile(r'<li[^>]*class="[^"]*s-item[^"]*"[^>]*>([\s\S]*?)</li>', re.IGNORECASE)
_LI_TITLE_RE = re.compile(r'<h3[^>]*class="[^"]*s-item__title[^"]*"[^>]*>([\s\S]*?)</h3>')
_LI_PRICE_RE = re.compile(r'class="[^"]*s-item__price[^"]*"[^>]*>([\s\S]*?)<')
_LI_LOC_RE = re.compile(r'class="[^"]*s-item__location[^"]*"[^>]*>([\s\S]*?)<')
_LI_IMG_RE = re.compile(r'<img[^>]*src="(https://i\.ebayimg\.com/[^"]+)"')
_TAG_RE = re.compile(r"<[^>]+>")


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", html_mod.unescape(s))).strip()


def _row(item_id: str, title: str, url: str, price, location, image, search_url) -> dict:
    return {
        "source": "ebay",
        "sourceLabel": "eBay Motors",
        "id": f"ebay-{item_id}",
        "title": title,
        "url": url,
        "price": price,
        "location": location,
        "nearby": False,
        "image": image,
        "date": None,  # eBay cards carry no list date; firstSeen covers recency
        "miles": None,
        "category": "for parts",
        "searchUrl": search_url,
    }


def _parse_s_cards(page: str, search_url: str) -> list[dict]:
    """Modern s-card river — chunk card-to-card (cards contain nested <li>s)."""
    starts = [(m.start(), m.group(1)) for m in _CARD_START_RE.finditer(page)]
    if not starts:
        return []
    results = []
    for i, (pos, item_id) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else min(pos + 30000, len(page))
        chunk = page[pos:end]
        title_m = _TITLE_RE.search(chunk)
        if not title_m or _clean(title_m.group(1)) == "Shop on eBay":
            continue  # the "Shop on eBay" promo tile also carries a data-listingid
        price_m = _PRICE_RE.search(chunk)
        loc_m = _LOC_RE.search(chunk)
        img_m = _IMG_RE.search(chunk)
        results.append(
            _row(
                item_id,
                _clean(title_m.group(1)),
                f"https://www.ebay.com/itm/{item_id}",
                _clean(price_m.group(1)) if price_m else None,
                _clean(loc_m.group(1)) if loc_m else None,
                img_m.group(1) if img_m else None,
                search_url,
            )
        )
    return results


def _parse_s_items(page: str, search_url: str) -> list[dict]:
    """Legacy s-item cards — some eBay variants still serve these."""
    results = []
    for m in _LI_RE.finditer(page):
        chunk = m.group(1)
        title_m = _LI_TITLE_RE.search(chunk)
        href_m = _HREF_RE.search(chunk)
        if not title_m or not href_m or "Shop on eBay" in _clean(title_m.group(1)):
            continue  # promo tile / non-listing card
        price_m = _LI_PRICE_RE.search(chunk)
        loc_m = _LI_LOC_RE.search(chunk)
        img_m = _LI_IMG_RE.search(chunk)
        results.append(
            _row(
                href_m.group(2),
                _clean(title_m.group(1)),
                f"https://www.ebay.com/itm/{href_m.group(2)}",
                _clean(price_m.group(1)) if price_m else None,
                _clean(loc_m.group(1)) if loc_m else None,
                img_m.group(1) if img_m else None,
                search_url,
            )
        )
    return results


def _parse(page: str, search_url: str) -> list[dict]:
    by_url = {}
    for r in _parse_s_cards(page, search_url) + _parse_s_items(page, search_url):
        by_url.setdefault(r["url"], r)
    return list(by_url.values())


def search(params: dict) -> dict:
    url = ebay_url(params["query"], params["zip"], params["radius"])
    try:
        page = browser_get(url)
    except BotWallError:
        return {"results": [], "errors": [WALLED]}
    if "No exact matches found" in page:
        return {"results": [], "errors": []}  # honest zero, not an error
    return {"results": _parse(page, url), "errors": []}