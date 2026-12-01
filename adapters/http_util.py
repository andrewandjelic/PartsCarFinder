"""Tiny stdlib HTTP helper shared by all adapters.

Optional upgrade: curl_cffi speaks a real Chrome TLS/HTTP2 fingerprint, which
is the only thing some bot walls actually check (pyp.com 403s any client
whose fingerprint isn't a real browser's, even with a perfect User-Agent).
The app still runs on stdlib alone; when curl_cffi is missing the walled
adapters report that plainly and the deep links + bookmarklets take over.
"""
from __future__ import annotations

import gzip
import urllib.request

try:
    from curl_cffi import requests as _browser_requests
except ImportError:  # optional — everything else in this app is stdlib
    _browser_requests = None

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


class BotWallError(RuntimeError):
    """A bot wall refused us — we report it, never try to get past it."""


def has_curl_cffi() -> bool:
    return _browser_requests is not None


def browser_get(url: str, referer: str | None = None, timeout: int = 25) -> str:
    """GET with Chrome's exact TLS/HTTP2 fingerprint (needs curl_cffi).

    Raises BotWallError when curl_cffi isn't installed or the site serves a
    challenge page — callers surface that as an honest error message.
    """
    if _browser_requests is None:
        raise BotWallError("needs `pip install curl_cffi` to look like a browser")
    headers = {"Referer": referer} if referer else None
    resp = _browser_requests.get(url, timeout=timeout, impersonate="chrome", headers=headers)
    body = resp.text
    served_a_wall = (
        resp.status_code in (403, 429)
        or "Pardon Our Interruption" in body  # eBay's own "checking your browser"
        or "Checking your browser" in body
        or "<title>Just a moment" in body  # Cloudflare interactive challenge
    )
    if served_a_wall:
        raise BotWallError(f"bot check (HTTP {resp.status_code}) — refused this run")
    resp.raise_for_status()
    return body


def vin_series(vin: str) -> str | None:
    """Land Rover Discovery generation from the VIN prefix."""
    v = (vin or "").upper()
    if v.startswith("SALJ"):
        return "Series I"
    if v.startswith("SALT"):
        return "Series II"
    return None


def get(url: str, timeout: int = 25, headers: dict | None = None) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            **(headers or {}),
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace")
