"""PartsCarFinder — local parts-car search dashboard.

Zero dependencies: Python 3.10+ stdlib only.  Run:  python server.py
Tries http://localhost:5050 first and walks up to the next free port if 5050
is taken .
"""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import alerts
import regions
import settings
from adapters import ADAPTERS, LINK_PROVIDERS, geo, vehicle

ROOT = Path(__file__).resolve().parent
PUBLIC_DIR = ROOT / "public"
DATA_DIR = ROOT / "data"
STATE_FILE = DATA_DIR / "state.json"

PREFERRED_PORT = 5050
CACHE_TTL = 5 * 60  # seconds

# ---------- persisted state (first-seen tracking, stars, hidden) ----------
_state_lock = threading.Lock()


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"firstSeen": {}, "starred": [], "hidden": []}


def _save_state(state: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


STATE = _load_state()

# ---------- search ----------
_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def is_donor(r: dict) -> bool:
    """A car to pull parts from: in a yard, sold for parts, or described that way."""
    return r.get("category") in ("in yard now", "yard stock", "for parts") or bool(
        vehicle.DONOR.search(r.get("title", "")))


class BadZip(ValueError):
    pass


def adapters_for(home: geo.Home) -> list[dict]:
    return ADAPTERS + [a for p in regions.active(home) for a in p.ADAPTERS]


def run_search(params: dict, sources: list[str] | None = None, open_only: bool = False) -> dict:
    """sources: adapter ids, or None for everything available at that ZIP."""
    home = geo.lookup(params.get("zip") or "")
    if not home:
        raise BadZip("Enter a US ZIP code" if not params.get("zip") else f"{params['zip']} is not a US ZIP code I know")
    available = [a for a in adapters_for(home) if a.get("open") or not open_only]
    sources = [a["id"] for a in available if sources is None or a["id"] in sources]
    key = json.dumps([params, sorted(sources)], sort_keys=True)
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_TTL:
            return {**hit[1], "cached": True}

    veh = vehicle.parse(params["query"], params.get("year_min"), params.get("year_max"))
    if not params.get("cl_query") or params["cl_query"] == params["query"]:
        params = {**params, "cl_query": veh.text}
    params = {**params, "query": veh.text, "vehicle": veh, "home": home}

    active = [a for a in available if a["id"] in sources]
    results: list[dict] = []
    errors: list[dict] = []

    with ThreadPoolExecutor(max_workers=max(len(active), 1)) as pool:
        futures = {pool.submit(a["search"], params): a["id"] for a in active}
        for fut, source_id in futures.items():
            try:
                out = fut.result()
                results.extend(out.get("results", []))
                errors.extend({"source": source_id, "error": e} for e in out.get("errors", []))
            except Exception as exc:  # noqa: BLE001 — a dead source shouldn't kill the search
                errors.append({"source": source_id, "error": str(exc)})

    if not veh.make:
        errors.append({"source": "yards", "error": "no make recognised in the search, so the yard inventories "
                       "were skipped — try e.g. \"toyota 4runner\""})
    results = [r for r in results if veh.year_ok(r.get("title", ""))]
    for r in results:
        r["match"] = "yes" if r.get("category") == "in yard now" else veh.match(r.get("title", ""))
        r["donor"] = is_donor(r)

    for r in results:
        r["distanceMi"] = geo.result_distance(r, home.at)
        if r["distanceMi"] is not None:
            r["nearby"] = r["distanceMi"] > 30  # "a nearby metro" rather than local; sorts after local

    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    with _state_lock:
        dirty = False
        for r in results:
            if r["url"] not in STATE["firstSeen"]:
                STATE["firstSeen"][r["url"]] = now
                dirty = True
            r["firstSeen"] = STATE["firstSeen"][r["url"]]
            r["starred"] = r["url"] in STATE["starred"]
            r["hidden"] = r["url"] in STATE["hidden"]
        if dirty:
            _save_state(STATE)

    links = []
    for provider in LINK_PROVIDERS + [p.search_links for p in regions.active(home) if hasattr(p, "search_links")]:
        try:
            links.extend(provider(params))
        except Exception as exc:  # noqa: BLE001
            errors.append({"source": "links", "error": str(exc)})

    payload = {
        "params": {**params, "vehicle": veh.as_dict(), "home": home.as_dict(), "sources": sources},
        "results": results,
        "errors": errors,
        "links": links,
        "fetchedAt": now,
    }
    with _cache_lock:
        _cache[key] = (time.time(), payload)
    return payload


# ---------- http ----------
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC_DIR), **kwargs)

    def end_headers(self):
        # Always revalidate (cheap 304s) — otherwise browsers heuristically keep
        # a stale app.js next to a fresh index.html after an edit.
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):  # quieter console
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)

    def _json(self, code: int, obj) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/search":
            q = parse_qs(parsed.query)
            try:
                query = (q.get("q") or ["land rover discovery"])[0].strip() or "land rover discovery"
                params = {
                    "query": query,
                    "cl_query": (q.get("clq") or [""])[0].strip() or query,
                    "zip": (q.get("zip") or [""])[0].strip() or settings.home_zip(),
                    "radius": min(int((q.get("radius") or ["100"])[0] or 100), 500),
                }
                for k in ("year_min", "year_max"):
                    val = (q.get(k) or [""])[0].strip()
                    if re.fullmatch(r"\d{4}", val):
                        params[k] = int(val)
                sources = [
                    s
                    for s in (q.get("sources") or [""])[0].split(",")
                    if s
                ] or None
                payload = run_search(params, sources)
                self._json(200, payload)
            except BadZip as exc:
                self._json(400, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})
            return
        if parsed.path == "/api/home":  # the saved ZIP, or ?zip= to look one up
            z = (parse_qs(parsed.query).get("zip") or [settings.home_zip()])[0]
            home = geo.lookup(z)
            if not home:
                self._json(200, {"zip": None, "savedZip": settings.home_zip()})
                return
            self._json(200, {
                **home.as_dict(), "savedZip": settings.home_zip(),
                "regions": [p.NAME for p in regions.active(home)], "yards": regions.yards(home),
                "sources": [{"id": a["id"], "label": a["label"], "kind": a["kind"]} for a in adapters_for(home)],
            })
            return
        super().do_GET()

    def do_POST(self):  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/home":
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                self._json(200, settings.save_zip(str(body.get("zip") or "").strip()).as_dict())
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})
            return
        if parsed.path == "/api/classify":  # pasted listings get the same labels as live ones
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                veh = vehicle.parse(str(body.get("query") or ""), body.get("year_min"), body.get("year_max"))
                self._json(200, [
                    {"match": veh.match(t) if veh.year_ok(t) else "no", "donor": bool(vehicle.DONOR.search(t))}
                    for t in map(str, body.get("titles") or [])])
            except Exception as exc:  # noqa: BLE001
                self._json(500, {"error": str(exc)})
            return
        if parsed.path != "/api/state":
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            listing_url, action = body.get("url"), body.get("action")
            if not listing_url or action not in ("star", "unstar", "hide", "unhide"):
                self._json(400, {"error": "url and valid action required"})
                return
            with _state_lock:
                lst = STATE["starred"] if "star" in action else STATE["hidden"]
                if action in ("star", "hide"):
                    if listing_url not in lst:
                        lst.append(listing_url)
                elif listing_url in lst:
                    lst.remove(listing_url)
                _save_state(STATE)
            self._json(200, {"ok": True})
        except Exception as exc:  # noqa: BLE001
            self._json(500, {"error": str(exc)})


def pick_port() -> int:
    env = os.environ.get("PORT")
    if env:
        return int(env)
    for port in range(PREFERRED_PORT, PREFERRED_PORT + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("no free port found near 5050")


if __name__ == "__main__":
    port = pick_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    note = "" if port == PREFERRED_PORT else f"  (5050 was busy)"
    print(f"PartsCarFinder running at http://localhost:{port}{note}", flush=True)
    print(alerts.start_watcher(run_search, dashboard=f"http://localhost:{port}"), flush=True)
    if "--open" in sys.argv:  # start.bat passes this; the port isn't known until now
        webbrowser.open(f"http://localhost:{port}")
    server.serve_forever()
