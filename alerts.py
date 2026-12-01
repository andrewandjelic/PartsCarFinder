"""Email alerts for new parts cars.

Once a day, re-run each search under "watches" in data/alerts.json and email
any match that hasn't been mailed before. A watch is a query like the search
box takes ("1996-2002 toyota 4runner") and "only":
    "series_one"  Discovery Series I only (the default watch)
    "parts_car"   in a yard, being parted out, or described as a project
    "all"         every listing for that car (loose parts excluded)
A watch's first check sends one "watching started" email listing what's out
there now; after that you only hear about new cars.

"The same car" means the same VIN when the source gives one (yards), else
the same title + price (catches Craigslist reposts and a truck cross-posted
to OfferUp), else the same link. What's been mailed lives in
data/alerts_sent.json, read fresh before every check — so a server restart,
or a scheduled `--once` run alongside the server, never re-mails a car.

Settings: data/alerts.json (created on first run; data/ is gitignored since
it holds the Gmail app password). Gmail needs an *app password*, not the
account password: https://myaccount.google.com/apppasswords (the sending
account needs 2-Step Verification on).

    python alerts.py --test   # send a test email
    python alerts.py --once   # run one check now (e.g. from Task Scheduler)
"""
from __future__ import annotations

import json
import re
import smtplib
import threading
import time
from email.message import EmailMessage
from pathlib import Path

import settings

DATA_DIR = Path(__file__).resolve().parent / "data"
CONFIG_FILE = DATA_DIR / "alerts.json"
SENT_FILE = DATA_DIR / "alerts_sent.json"
DEFAULTS = {
    "enabled": True,
    "to": "",                              # where alerts go
    "smtp_user": "",                       # the Gmail account that sends
    "smtp_app_password": "",               # paste the 16-letter app password here
    "smtp_host": "smtp.gmail.com",
    "smtp_port": 465,
    "every_hours": 24,
    "zip": "",                             # blank = the ZIP saved in the dashboard
    "radius": 300,
    "watches": [{"query": "land rover discovery", "only": "series_one"}],
    "include_yards": True,  # u-pull arrivals (Wrench A Part, Row52, ...)
}
# Checks use open sources only — the Car-Part wall is left alone, and the PYP /
# eBay adapters (browser impersonation) are not put on a timer.
# Craigslist's OR syntax catches more Discoverys than the plain words do
CL_QUERIES = {"land rover discovery": "rover (discovery|disco)"}
DASHBOARD = "http://localhost:5050"
_lock = threading.Lock()


def load_config() -> dict:
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        cfg = {}
    merged = {**DEFAULTS, **cfg}
    if merged != cfg:  # first run, or new keys since — write them out to edit
        DATA_DIR.mkdir(exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged


def is_configured(cfg: dict) -> bool:
    return all(str(cfg[k]).strip() for k in ("to", "smtp_user", "smtp_app_password"))


def _load_sent() -> dict | None:
    """None = never checked before (first run)."""
    try:
        return json.loads(SENT_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _save_sent(sent: dict) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    tmp = SENT_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(sent, indent=2), encoding="utf-8")
    tmp.replace(SENT_FILE)


# ---------- Series I detection (mirrors detectGen() in public/app.js) ----------
_DISCO = re.compile(r"\b(discovery|discover|disco|d1)\b")
_D1 = re.compile(r"\b(series i|series 1|discovery i|discovery 1|disco 1|disco i|d1|se7|lse|xd|50th|3\.9|14cux)\b")
_D2 = re.compile(r"\b(series ii|series 2|discovery ii|discovery 2|disco 2|disco ii|d2|td5|4\.6)\b")
_PARTING = re.compile(r"\b(parting|part out|parts car|parts truck|whole|complete)\b")
_VIN = re.compile(r"\b(SAL[A-HJ-NPR-Z0-9]{14})\b", re.I)


def is_series_one(title: str) -> bool:
    t = " " + re.sub(r"[^a-z0-9.]+", " ", title.lower()) + " "
    if not _DISCO.search(t) or re.search(r"\bsport\b", t):
        return False
    year_m = re.search(r"\b(19[89]\d|20[0-2]\d)\b", t)
    year = int(year_m.group(1)) if year_m else None
    if _D2.search(t):
        return False
    if _D1.search(t) or (year == 1999 and re.search(r"\bsd\b", t)):
        return True  # adapters append "— Series I" when the VIN says SALJ
    return year is not None and 1994 <= year <= 1998


def wanted(r: dict, cfg: dict, only: str = "series_one") -> bool:
    """A real vehicle — not a floor mat for one, and not one you hid."""
    if r.get("hidden"):
        return False
    if only == "series_one":
        if not is_series_one(r.get("title", "")):
            return False
    elif r.get("match") != "yes" or (only == "parts_car" and not r.get("donor")):
        return False
    if r.get("category") == "auto parts" and not _PARTING.search(r["title"].lower()):
        return False
    if r.get("category") in ("in yard now", "yard stock") and not cfg["include_yards"]:
        return False
    return True


def car_keys(r: dict) -> list[str]:
    """Every identity this listing could be recognised by later."""
    vin = r.get("vin")
    for s in (r.get("url"), r.get("id"), r.get("title")):
        m = not vin and _VIN.search(s or "")
        if m:
            vin = m.group(1)
    if vin:
        return [f"vin:{vin.upper()}"]
    title = re.sub(r"[^a-z0-9]+", " ", r.get("title", "").lower().split(" — ")[0]).strip()
    price = re.sub(r"\D", "", r.get("price") or "")
    keys = [f"url:{r['url']}"] + ([f"id:{r['id']}"] if r.get("id") else [])
    if price:  # title alone is too generic ("1997 land rover discovery")
        keys.append(f"listing:{title}|{price}")
    return keys


# ---------- email ----------
def _describe(r: dict) -> str:
    bits = [r.get("price"), r.get("location"),
            f"{r['distanceMi']} mi away" if r.get("distanceMi") is not None else None,
            r.get("date") and f"listed {r['date']}", r.get("sourceLabel") or r.get("source")]
    return f"{r['title']}\n  " + " · ".join(b for b in bits if b) + f"\n  {r['url']}"


def send_email(cfg: dict, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = f"PartsCarFinder <{cfg['smtp_user']}>"
    msg["To"] = cfg["to"]
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP_SSL(cfg["smtp_host"], int(cfg["smtp_port"]), timeout=30) as smtp:
        smtp.login(cfg["smtp_user"], cfg["smtp_app_password"].replace(" ", ""))
        smtp.send_message(msg)


# ---------- the check ----------
def check_once(run_search, cfg: dict | None = None, dashboard: str = DASHBOARD) -> int:
    """Run every watch; email cars never mailed before. Returns how many."""
    cfg = cfg or load_config()
    total, failed = 0, None
    for watch in cfg["watches"]:
        try:
            total += _check_watch(run_search, cfg, watch, dashboard)
        except smtplib.SMTPAuthenticationError:
            raise  # every other watch would fail the same way
        except Exception as exc:  # noqa: BLE001 — one bad watch shouldn't stop the rest
            failed = exc
    if failed:
        raise failed  # the caller reports it and tries again in an hour
    with _lock:
        sent = _load_sent() or {"keys": {}, "started": []}
        sent["lastCheck"] = time.time()
        _save_sent(sent)
    return total


def _check_watch(run_search, cfg: dict, watch: dict, dashboard: str) -> int:
    query, only = watch["query"], watch.get("only", "parts_car")
    name = "Series I Discoverys" if only == "series_one" else query + (" parts cars" if only == "parts_car" else "")
    watch_id = f"{query.lower()}|{only}"
    params = {"query": query, "cl_query": CL_QUERIES.get(query.lower(), query),
              "zip": cfg["zip"] or settings.home_zip(), "radius": int(watch.get("radius", cfg["radius"]))}
    hits = [r for r in run_search(params, open_only=True)["results"] if wanted(r, cfg, only)]

    with _lock:
        sent = _load_sent() or {"keys": {}, "lastCheck": None}
        # files from before watches existed only ever tracked the Series I search
        started = sent.setdefault("started", ["land rover discovery|series_one"] if sent["keys"] or sent["lastCheck"] else [])
        first_run = watch_id not in started
        new, batch_keys = [], set()
        for r in hits:
            keys = car_keys(r)
            if any(k in sent["keys"] or k in batch_keys for k in keys):
                continue  # mailed before, or a duplicate of one already in this email
            batch_keys.update(keys)
            new.append(r)

        if new or first_run:
            new.sort(key=lambda r: r["distanceMi"] if r.get("distanceMi") is not None else 99999)
            if first_run:
                subject = f"PartsCarFinder is watching for {name} — {len(new)} listed right now"
                intro = (f"Once a day I'll check for {name} within {params['radius']} mi "
                         f"of {params['zip']} and email you only about cars you haven't heard about. "
                         f"Here's what's out there today:")
            else:
                subject = f"🏆 {len(new)} new: {name} — PartsCarFinder"
                intro = "New since the last check:"
            listings = [_describe(r) for r in new] or ["(none right now)"]
            send_email(cfg, subject, "\n\n".join(
                [intro, *listings, f"Dashboard: {dashboard}  ·  settings: {CONFIG_FILE}"]))

        # record only after the mail went out, so a failed send is retried next time
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        for r in new:
            for k in car_keys(r):
                sent["keys"][k] = {"title": r["title"], "emailed": now}
        if first_run:
            started.append(watch_id)
        _save_sent(sent)
    return len(new)


def start_watcher(run_search, dashboard: str = DASHBOARD) -> str:
    """Start the background thread if configured; returns a status line."""
    cfg = load_config()
    if not cfg["enabled"]:
        return "Email alerts: off (enabled=false in data/alerts.json)"
    if not is_configured(cfg):
        return f"Email alerts: not set up — fill in to, smtp_user and smtp_app_password in {CONFIG_FILE}"

    def loop():
        time.sleep(60)  # let the dashboard's own first search go first
        while True:
            every = max(float(load_config()["every_hours"]), 1) * 3600
            last = (_load_sent() or {}).get("lastCheck") or 0
            if time.time() - last < every:  # checked recently (maybe before a restart)
                time.sleep(min(every - (time.time() - last), 3600))
                continue
            try:
                n = check_once(run_search, dashboard=dashboard)
                print(f"[alerts] daily check done — {n} new car(s) emailed" if n
                      else "[alerts] daily check done — nothing new", flush=True)
            except smtplib.SMTPAuthenticationError:
                print("[alerts] Gmail rejected the login — check smtp_user / smtp_app_password", flush=True)
                time.sleep(3600)
            except Exception as exc:  # noqa: BLE001 — never take the server down
                print(f"[alerts] check failed: {exc}", flush=True)
                time.sleep(3600)

    threading.Thread(target=loop, name="parts-car-alerts", daemon=True).start()
    return f"Email alerts: on — daily check of {len(cfg['watches'])} search(es), mailing {cfg['to']}"


if __name__ == "__main__":
    import sys

    cfg = load_config()
    if not is_configured(cfg):
        sys.exit(f"Fill in to, smtp_user and smtp_app_password in {CONFIG_FILE} first.")
    if "--test" in sys.argv:
        send_email(cfg, "PartsCarFinder test email",
                   "Email alerts are working. You'll hear from me when a new match shows up.")
        print(f"Test email sent to {cfg['to']}")
    elif "--once" in sys.argv:
        from server import run_search

        n = check_once(run_search, cfg)
        print(f"Emailed {n} listing(s)" if n else "Nothing new")
    else:
        print(__doc__)
