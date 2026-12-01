"""The user's home ZIP, in data/settings.json (gitignored).

Asked for on first run; change it from the dashboard or by editing the file.
"""
from __future__ import annotations

import json
from pathlib import Path

from adapters import geo

DATA_DIR = Path(__file__).resolve().parent / "data"
FILE = DATA_DIR / "settings.json"


def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def home_zip() -> str:
    """The saved ZIP, or "" before first-run setup."""
    z = str(_read(FILE).get("zip") or "")
    if not z:  # installs from before settings.json kept it with the alerts
        z = str(_read(DATA_DIR / "alerts.json").get("zip") or "")
    return z if geo.lookup(z) else ""


def save_zip(z: str) -> geo.Home:
    home = geo.lookup(z)
    if not home:
        raise ValueError(f"{z!r} is not a US ZIP code I know")
    DATA_DIR.mkdir(exist_ok=True)
    FILE.write_text(json.dumps({**_read(FILE), "zip": home.zip}, indent=2), encoding="utf-8")
    return home
