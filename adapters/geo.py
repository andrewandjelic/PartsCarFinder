"""Where the user is, and how far each listing is from there.

A ZIP becomes coordinates, city and state from Census tables bundled in
adapters/data (rebuild with tools/build_geo.py). Nothing here goes online
except the Craigslist region list, which is cached for 30 days.

Distance per result: explicit distanceMi (Car-Part gives road miles) > listing
lat/lon > a ZIP or "City, ST" in its location. Straight-line miles.
"""
from __future__ import annotations

import csv
import functools
import gzip
import io
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "PR": "Puerto Rico", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
_STATE_KEY = {**{ab.lower(): ab for ab in STATES}, **{name.lower(): ab for ab, name in STATES.items()}}
# First three ZIP digits -> state. Border towns make "nearest place" unreliable.
_ZIP3 = [
    (5, 5, "NY"), (6, 7, "PR"), (9, 9, "PR"), (10, 27, "MA"), (28, 29, "RI"), (30, 38, "NH"),
    (39, 49, "ME"), (50, 54, "VT"), (55, 55, "MA"), (56, 59, "VT"), (60, 69, "CT"), (70, 89, "NJ"),
    (100, 149, "NY"), (150, 196, "PA"), (197, 199, "DE"), (200, 200, "DC"), (201, 201, "VA"),
    (202, 205, "DC"), (206, 219, "MD"), (220, 246, "VA"), (247, 268, "WV"), (270, 289, "NC"),
    (290, 299, "SC"), (300, 319, "GA"), (320, 349, "FL"), (350, 369, "AL"), (370, 385, "TN"),
    (386, 397, "MS"), (398, 399, "GA"), (400, 427, "KY"), (430, 459, "OH"), (460, 479, "IN"),
    (480, 499, "MI"), (500, 528, "IA"), (530, 549, "WI"), (550, 567, "MN"), (569, 569, "DC"),
    (570, 577, "SD"), (580, 588, "ND"), (590, 599, "MT"), (600, 629, "IL"), (630, 658, "MO"),
    (660, 679, "KS"), (680, 693, "NE"), (700, 714, "LA"), (716, 729, "AR"), (730, 732, "OK"),
    (733, 733, "TX"), (734, 749, "OK"), (750, 799, "TX"), (800, 816, "CO"), (820, 831, "WY"),
    (832, 838, "ID"), (840, 847, "UT"), (850, 865, "AZ"), (870, 884, "NM"), (885, 885, "TX"),
    (889, 898, "NV"), (900, 961, "CA"), (967, 968, "HI"), (970, 979, "OR"), (980, 994, "WA"),
    (995, 999, "AK"),
]


def state_of_zip(z: str) -> str | None:
    n = int(z[:3])
    return next((st for lo, hi, st in _ZIP3 if lo <= n <= hi), None)


def _rows(name: str):
    return csv.reader(io.StringIO(gzip.decompress((DATA / name).read_bytes()).decode("utf-8")))


@functools.lru_cache(maxsize=1)
def _zips() -> dict[str, tuple[float, float]]:
    return {z: (float(a), float(b)) for z, a, b in _rows("zips.csv.gz")}


@functools.lru_cache(maxsize=1)
def _places() -> list[tuple[str, str, float, float, float]]:
    return [(st, n, float(a), float(b), float(r)) for st, n, a, b, r in _rows("places.csv.gz")]


def _key(name: str) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("'", ""))
    s = re.sub(r"\bsaint\b", "st", s)
    return re.sub(r"\s+", " ", re.sub(r"\bft\b", "fort", s)).strip()


# people name these by the city; the Census names the merged government
_CITY_ALIASES = {("nashville", "TN"): "nashville davidson", ("louisville", "KY"): "louisville jefferson county",
                 ("lexington", "KY"): "lexington fayette", ("athens", "GA"): "athens clarke county",
                 ("augusta", "GA"): "augusta richmond county", ("honolulu", "HI"): "urban honolulu",
                 ("boise", "ID"): "boise city", ("new york", "NY"): "new york"}


@functools.lru_cache(maxsize=1)
def _by_name() -> dict[str, list[tuple[str, float, float]]]:
    out: dict[str, list[tuple[str, float, float]]] = {}
    for st, name, lat, lon, _ in _places():
        out.setdefault(_key(name), []).append((st, lat, lon))
    for (alias, st), full in _CITY_ALIASES.items():
        hits = [p for p in out.get(full, []) if p[0] == st]
        if hits and not any(p[0] == st for p in out.get(alias, [])):
            out.setdefault(alias, []).append(hits[0])
    return out


def haversine_miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 3958.8 * 2 * math.asin(math.sqrt(h))


@dataclass(frozen=True)
class Home:
    zip: str
    lat: float
    lon: float
    city: str
    state: str  # "IL"

    @property
    def at(self) -> tuple[float, float]:
        return self.lat, self.lon

    @property
    def state_name(self) -> str:
        return STATES[self.state]

    @property
    def label(self) -> str:
        return f"{self.city}, {self.state}"

    def miles_to(self, lat: float, lon: float) -> float:
        return haversine_miles(self.at, (lat, lon))

    def as_dict(self) -> dict:
        return {**asdict(self), "label": self.label}


@functools.lru_cache(maxsize=64)
def lookup(zip_code: str) -> Home | None:
    """Home for a US ZIP, or None if there is no such place."""
    z = (zip_code or "").strip()
    if not re.fullmatch(r"[0-9]{5}", z):
        return None
    state = state_of_zip(z)
    if not state:
        return None
    at = _zips().get(z)
    if at is None:  # PO-box and single-building ZIPs — middle of their area
        near = [c for k, c in _zips().items() if k[:3] == z[:3]]
        if not near:
            return None
        at = (sum(a for a, _ in near) / len(near), sum(b for _, b in near) / len(near))
    # distance to the edge, not the centre: downtown Chicago is nearer Cicero's centre
    best = min((p for p in _places() if p[0] == state),
               key=lambda p: haversine_miles(at, (p[2], p[3])) - p[4], default=None)
    return Home(z, *at, best[1] if best else STATES[state], state)


_STATE_ALT = "|".join(sorted((*STATES, *STATES.values()), key=len, reverse=True))
_CITY_STATE = re.compile(rf"([A-Za-z][A-Za-z .'\-]*?),?\s+({_STATE_ALT})\b(?:\s+(\d{{5}}))?", re.I)


def locate(text: str, origin: tuple[float, float]) -> tuple[float, float] | None:
    """Coordinates for "City, ST", "Yard, City, State 60609" or a bare city name."""
    text = (text or "").strip()
    for part in re.split(r" · |, (?=[^,]*,)", text):
        for m in _CITY_STATE.finditer(part):
            if m.group(3) in _zips():
                return _zips()[m.group(3)]
            st = _STATE_KEY[m.group(2).lower()]
            for s, lat, lon in _by_name().get(_key(m.group(1)), []):
                if s == st:
                    return lat, lon
    # a bare name counts only as the whole text, and only for a place nearby
    near = [(haversine_miles(origin, (lat, lon)), lat, lon) for _, lat, lon in _by_name().get(_key(text), [])]
    if near and min(near)[0] <= 300:
        return min(near)[1:]
    return None


def result_distance(r: dict, origin: tuple[float, float]) -> int | None:
    if r.get("distanceMi") is not None:
        return r["distanceMi"]
    try:
        return round(haversine_miles((float(r["lat"]), float(r["lon"])), origin))
    except (KeyError, TypeError, ValueError):
        pass
    at = locate(str(r.get("location") or ""), origin)
    return round(haversine_miles(at, origin)) if at else None


# ---------- Craigslist region ----------
def craigslist_area(home: Home) -> dict:
    """{"id", "host"} of the nearest US Craigslist site."""
    from .vehicle import cached_json

    try:
        areas = cached_json("craigslist_areas", "https://reference.craigslist.org/Areas")
        a = min((a for a in areas if a.get("Country") == "US"),
                key=lambda a: home.miles_to(a["Latitude"], a["Longitude"]))
        return {"id": a["AreaID"], "host": a["Hostname"]}
    except Exception:  # noqa: BLE001 — the search follows the ZIP anyway; this only sets links
        return {"id": 1, "host": None}


# Marketplace only understands some city names; these were checked to open on
# the right city. Anywhere else the link uses the location saved in Facebook.
FB_CITIES = {
    "atlanta", "austin", "boston", "charlotte", "chicago", "cleveland", "dallas", "denver",
    "detroit", "houston", "kansascity", "miami", "minneapolis", "nashville", "orlando",
    "phoenix", "pittsburgh", "portland", "sanantonio", "sandiego", "seattle",
}


def fb_path(home: Home) -> str:
    host = craigslist_area(home)["host"]
    return host if host in FB_CITIES else "category"
