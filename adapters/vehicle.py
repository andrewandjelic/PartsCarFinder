"""Turns a search box query ("1996-2002 toyota 4runner") into make, model and
years, and decides whether a listing title or yard model name matches it.

Make and model names come from Wrench A Part's open catalog (cached 30 days in
data/catalog.json); with no network and no cache, a built-in make list is used
and models are matched on the typed words alone.

Spelling is normalised by splitting letters from digits, so F150, F-150 and
"F 150" agree, as do 4Runner and "4 RUNNER".
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .http_util import get

CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "catalog.json"
CACHE_TTL = 30 * 86400
_lock = threading.Lock()

MAKES = (
    "ACURA,ALFA ROMEO,AMC,AUDI,BMW,BUICK,CADILLAC,CHEVROLET,CHRYSLER,DAEWOO,DAIHATSU,DATSUN,"
    "DODGE,EAGLE,FIAT,FORD,GENESIS,GEO,GMC,HONDA,HUMMER,HYUNDAI,INFINITI,INTERNATIONAL,ISUZU,"
    "JAGUAR,JEEP,KIA,LAND ROVER,LEXUS,LINCOLN,MASERATI,MAZDA,MERCEDES-BENZ,MERCURY,MERKUR,MG,"
    "MINI,MITSUBISHI,NISSAN,OLDSMOBILE,OPEL,PEUGEOT,PLYMOUTH,PONTIAC,PORSCHE,RAM,RENAULT,SAAB,"
    "SATURN,SCION,SMART,STUDEBAKER,SUBARU,SUZUKI,TESLA,TOYOTA,TRIUMPH,VOLKSWAGEN,VOLVO"
).split(",")
MAKE_ALIASES = {"chevy": "CHEVROLET", "vw": "VOLKSWAGEN", "mercedes": "MERCEDES-BENZ",
                "benz": "MERCEDES-BENZ", "landrover": "LAND ROVER", "infinity": "INFINITI",
                "olds": "OLDSMOBILE", "caddy": "CADILLAC"}
# same car, different badge word
SYNONYMS = {"miata": ["mx-5", "mx-5 miata"], "mx-5": ["miata"], "solara": ["camry solara"]}
DONOR = re.compile(
    r"\b(part(ing|ed)?[ -]*out|for parts|parts (car|truck|vehicle|only|or repair)|whole (car|truck)|"
    r"salvage|project|mechanics? special|non[ -]?running|not running|doesn.?t run|no start|"
    r"wrecked|blown|bad (engine|motor|transmission|trans)|needs (engine|motor|transmission)|donor)\b", re.I)
_YEAR = r"(?:19[5-9]\d|20[0-3]\d)"
_SPAN = re.compile(rf"\b({_YEAR})(?:\s*(?:-|–|to)\s*({_YEAR}|\d\d)\b)?")


# ---------- catalog ----------
def _read_cache() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def cached_json(key: str, url: str, headers: dict | None = None, fetch=None):
    """GET JSON (or call fetch()), kept on disk for 30 days (stale copy used if the source is down)."""
    with _lock:
        hit = _read_cache().get(key)
    if hit and time.time() - hit["at"] < CACHE_TTL:
        return hit["data"]
    try:
        data = fetch() if fetch else json.loads(get(url, headers=headers))
    except Exception:  # noqa: BLE001 — an old catalog beats none
        if hit:
            return hit["data"]
        raise
    with _lock:
        store = _read_cache()
        store[key] = {"at": time.time(), "data": data}
        CACHE_FILE.parent.mkdir(exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(store), encoding="utf-8")
        tmp.replace(CACHE_FILE)
    return data


_models: dict[str, list[str]] | None = None
_models_retry = 0.0


def models_by_make() -> dict[str, list[str]]:
    global _models, _models_retry
    if _models is None and time.time() >= _models_retry:
        try:
            out: dict[str, list[str]] = {}
            for m in cached_json("models", "https://api.wrenchapart.com/v1/models"):
                make = ((m.get("make") or {}).get("name") or "").upper()
                if make and m.get("name"):
                    out.setdefault(make, []).append(m["name"])
            _models = out
        except Exception:  # noqa: BLE001 — run on the built-in make list, retry later
            _models_retry = time.time() + 600
    return _models or {}


# ---------- spelling ----------
def toks(s: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+", (s or "").lower())


def _strip_make(tokens: list[str], make: str | None) -> list[str]:
    mk = toks(make or "")
    return tokens[len(mk):] if mk and tokens[:len(mk)] == mk and len(tokens) > len(mk) else tokens


def _prefix(short: list[str], long: list[str]) -> bool:
    """short is the start of long; a truncated last word ("GRAND CHER") counts."""
    if not short or len(short) > len(long) or short[:-1] != long[:len(short) - 1]:
        return False
    a, b = short[-1], long[len(short) - 1]
    return a == b or (len(a) >= 4 and a.isalpha() and len(short) == len(long) and b.startswith(a))


def _find(needle: list[str], hay: list[str]) -> int:
    n = len(needle)
    return next((i for i in range(len(hay) - n + 1) if hay[i:i + n] == needle), -1) if n else -1


def _span(m: re.Match) -> tuple[int, int]:
    lo = hi = int(m.group(1))
    if m.group(2):
        hi = int(m.group(2)) if len(m.group(2)) == 4 else lo // 100 * 100 + int(m.group(2))
        hi += 100 if hi < lo else 0
    return lo, hi


# ---------- the parsed search ----------
@dataclass
class Vehicle:
    make: str | None = None          # catalog spelling, e.g. "MERCEDES-BENZ"
    model: str | None = None         # as typed, minus make and years
    years: tuple[int, int] | None = None
    text: str = ""                   # the query without its years
    wants: list[list[str]] = field(default_factory=list)

    @property
    def is_land_rover(self) -> bool:
        return self.make == "LAND ROVER"

    def as_dict(self) -> dict:
        return {"make": self.make, "model": self.model, "years": self.years, "text": self.text}

    def catalog_spellings(self, limit: int = 2) -> list[str]:
        """Model as a yard would spell it ("f150" → "F-150"), then as typed."""
        if not self.model:
            return []
        names = [n for n in models_by_make().get(self.make or "", []) if toks(n) in self.wants]
        return list(dict.fromkeys([*names[:1], self.model.upper()]))[:limit]

    def matches_model(self, name: str) -> bool:
        """Does a yard's model name fit this search?"""
        if not self.model:
            return True
        if self.is_land_rover and self.model in ("discovery", "defender"):
            return self.model in (name or "").lower()
        cand = _strip_make(toks(name), self.make)
        return any(_prefix(w, cand) or _prefix(cand, w) for w in self.wants)

    def year_ok(self, title: str) -> bool:
        """False only when the title names a year (or span) outside the range."""
        m = self.years and _SPAN.search(title or "")
        if not m:
            return True
        lo, hi = _span(m)
        return lo <= self.years[1] and hi >= self.years[0]

    def match(self, title: str) -> str:
        """'yes' | 'maybe' | 'no' for a free-text listing title."""
        tt = toks(title)
        if not self.make:
            words = toks(self.text)
            hits = sum(w in tt for w in words)
            return "yes" if words and hits == len(words) else "maybe" if hits else "no"
        mk = toks(self.make)
        names = [mk] + [toks(a) for a, full in MAKE_ALIASES.items() if full == self.make]
        make_at = [(i, len(n)) for n in names for i in [_find(n, tt)] if i >= 0]
        if not self.model:
            return "yes" if make_at else "no"
        own = [_strip_make(toks(n), self.make) for n in models_by_make().get(self.make, [])]
        for w in self.wants:
            at = _find(w, tt)
            if at < 0:
                continue
            if all(x.isdigit() for x in w) or len("".join(w)) < 3:
                # "240", "3", "X5" mean nothing unless the make is right in front
                if any(tt[i + n:i + n + len(w)] == w for i, n in make_at):
                    return "yes"
                return "maybe" if make_at else "no"
            # "Cherokee" inside "Grand Cherokee" is another model
            for o in own:
                k = _find(w, o)
                if k > 0 and at >= k and tt[at - k:at - k + len(o)] == o and o not in self.wants:
                    return "no"
            return "yes" if make_at or not self._other_make(tt) else "maybe"
        for w in self.wants:  # the model is there but not the trim ("mustang gt" → "Mustang")
            for k in range(len(w) - 1, 0, -1):
                if w[:k] in own and len("".join(w[:k])) > 2 and _find(w[:k], tt) >= 0:
                    return "maybe"
        if make_at and not any(len("".join(o)) > 2 and o != mk and _find(o, tt) >= 0 for o in own):
            return "maybe"  # right make, model not in the title
        return "no"

    def _other_make(self, tt: list[str]) -> bool:
        return any(m != self.make and len(m) > 3 and _find(toks(m), tt) >= 0 for m in MAKES)


def _take_years(q: str) -> tuple[tuple[int, int] | None, str]:
    """The year or span in a query, and the query without it."""
    for m in _SPAN.finditer(q):
        if m.group(0) == "2002" and re.search(r"\bbmw\b", q, re.I):
            continue  # the BMW 2002 is a model
        return _span(m), q[:m.start()] + " " + q[m.end():]
    return None, q


def parse(query: str, year_min: int | None = None, year_max: int | None = None) -> Vehicle:
    years, text = _take_years(query)
    if year_min or year_max:
        lo, hi = year_min or 1900, year_max or 2100
        years = (min(lo, hi), max(lo, hi))
    text = re.sub(r"\s+", " ", text).strip() or query.strip()
    low = text.lower()
    v = Vehicle(years=years, text=text)

    other = any(re.search(rf"\b{re.escape(m.lower())}\b", low) for m in MAKES if m != "LAND ROVER")
    if not other and re.search(
            r"\brover\b|\b(landrover|discovery|disco|d1|defender|d90|d110|d130|freelander)\b", low):
        v.make = "LAND ROVER"
        if re.search(r"\b(discovery|disco|d1)\b", low):
            v.model = "discovery"
        elif re.search(r"\b(defender|d90|d110|d130)\b", low):
            v.model = "defender"
        elif not re.search(r"\b(classic|county|tdi|rhd)\b", low):  # those search every Land Rover
            v.model = re.sub(r"\bland ?rover\b", "", low).strip() or None
    else:
        rest = low
        names = {m.lower(): m for m in (*MAKES, *models_by_make())}
        names.update({m.lower().replace("-", " "): m for m in MAKES if "-" in m})
        names.update(MAKE_ALIASES)
        for n in sorted(names, key=len, reverse=True):
            m = re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", low)
            if m:
                v.make = names[n]
                rest = low[:m.start()] + " " + low[m.end():]
                break
        rest = re.sub(r"\s+", " ", rest).strip()
        if not v.make:  # "4runner", "mustang gt" — the one make that has that model
            words = toks(rest)
            for k in range(len(words), 0, -1):
                owners = {mk for mk, ms in models_by_make().items() for n in ms if toks(n) == words[:k]}
                if len(owners) == 1 and len("".join(words[:k])) > 2:
                    v.make = owners.pop()
                if owners:
                    break
        v.model = (rest or None) if v.make else None
    if v.model:
        base = [v.model, *SYNONYMS.get(v.model, [])]
        v.wants = [w for w in (_strip_make(toks(b), v.make) for b in base) if w]
        one = v.wants[0] if v.wants else []
        if v.make == "BMW" and one and re.fullmatch(r"[1-8]\d\d", one[0]):
            v.wants.append([one[0][0], "series"])
        if v.make == "MERCEDES-BENZ" and len(one) == 2 and one[0].isalpha() and one[1].isdigit():
            v.wants.append([one[0], "class"])
    return v
