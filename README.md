# PartsCarFinder

Find **parts cars / donor vehicles** anywhere in the US — Craigslist,
OfferUp, junkyard inventories, and Facebook Marketplace — in one local dashboard.

Built for hunting **Land Rover Discovery 1** (1994–1998 US) donors, and that
search is the default, but it works for **any car**: pick "Any car" and type a
make and model, with years if you like (`1996-2002 toyota 4runner`).

For other cars, every listing is checked against the make, model and years.
Cars in a yard, being parted out, or described as a project get the gold badge;
ordinary sales and loose parts come next; different cars go to the noise filter.
Good to know:

- Include the make. A model alone works only when one make uses the name.
- BYOT is searched one year at a time, so it needs a range of 12 years or less.
- Car-Part.com's exact links are Discovery only; other cars get its search form.
- Yards name some cars differently: for a 1990s Ram, search `dodge ram 1500`.

## Run it

Double-click **`start.bat`** — it finds Python, starts the server, and opens
the dashboard in your browser on whatever port it landed on. Or by hand:

```bash
python server.py          # add --open to launch the browser too
```

Zero dependencies — Python 3.10+ stdlib only. It tries **http://localhost:5050**
first and walks up to the next free port automatically (and says so) when 5050
is taken.

**Optional:** `pip install curl_cffi` lets the server present a genuine
Chrome TLS/HTTP2 fingerprint (not just a browser UA). With it, LKQ Pick Your
Part is searched live and eBay usually is; without it those two fall back to
their links + bookmarklets. Everything else runs on stdlib regardless.

## Your area

The first run asks for a ZIP and saves it in `data/settings.json` (gitignored).
To move, search a different ZIP and press **make this my ZIP**.

Craigslist, OfferUp, eBay, Row52, Pick Your Part (the six nearest yards), and the
Facebook and Car-Part links all follow the ZIP. Facebook only understands some
city names, so outside the 21 checked ones its links open on the location saved
in your Facebook account.

Independent yards each have their own website, so they come in **region packs**
that switch on near them. `regions/central_texas` is the only one so far. To add
yours, copy that folder to, say, `regions/chicago`, and set:

```python
NAME = "Chicago"
CENTER = (41.88, -87.63)   # lat, lon
RADIUS = 120               # miles: the pack is on within this
ADAPTERS = []              # one per yard website; [] is fine to start
```

Then list local yards in its `yards.json` (the call list). An adapter is one
function, `search(params)`, returning listings; `wrenchapart.py` is a short
example for a yard with a JSON API and `picknpullsa.py` for one without. Nothing
outside the folder needs editing. With no pack, the national sources still run
and the dashboard links to a map of nearby salvage yards.

## Who can run this

Anyone in the US with Python 3.10+. It is a **local, single-user app**, not a
website to host. It binds to 127.0.0.1, has no login, keeps one shared set of
stars and hides, and its sources may block datacenter IPs. `start.bat` is
Windows only; use `python server.py --open` elsewhere (tested on Windows only).

## Email alerts

While the server runs, it checks once a day for Series I Discoverys (300 mi of
your ZIP by default), or whatever you list under `watches` in `data/alerts.json`:

```json
"watches": [
  {"query": "land rover discovery", "only": "series_one"},
  {"query": "1996-2002 toyota 4runner", "only": "parts_car"}
]
```

`only` is `series_one` (Discovery only), `parts_car`, or `all`. A watch can have
its own `radius`. It emails **only cars you haven't been told about** — the
same car is recognised by VIN (yards), by title + price (Craigslist reposts,
cross-posts to OfferUp), or by link. The first check sends one "watching
started" email with what's listed today. Hidden listings, D1 accessories in
auto parts, and D2s are skipped; "parting out" D1s count.

1. Turn on 2-Step Verification for the sending Gmail account, then create an
   app password at https://myaccount.google.com/apppasswords.
2. In `data/alerts.json` (created on first run; `data/` is gitignored), paste
   it into `smtp_app_password` and set `smtp_user` and `to`. The alert radius and interval live there too; a blank `zip`
   means the one saved in the dashboard.
3. `python alerts.py --test` sends a test email; restart `start.bat` and the
   console shows `Email alerts: on`.

Checks only happen while the server is up (a restart never re-checks within
24 h or re-mails anyone). For a daily check with the dashboard closed, point
Windows Task Scheduler at `python alerts.py --once`. The watcher searches the
open sources only (Craigslist, OfferUp, Row52 and the region pack's yards) — not PYP, eBay or Car-Part.

## Sources

| Source | How | Notes |
|---|---|---|
| **Craigslist** | live (JSON API + HTML fallback) | cars+trucks **and** auto-parts, your ZIP + radius (nearby metros included); supports CL's OR syntax — the D1 preset searches `rover (discovery\|disco)` |
| **OfferUp** | live | server-rendered JSON; location set with the site's own `ou.location` cookie (it ignores a location in the URL) |
| **Car-Part.com** | deep links + importer | full-service recycler stock — a yard listing a Disco engine has a Disco carcass. Cloudflare-walled to non-browser clients since Sep 2026: open a one-click part link (both engine eras, '95 3.9 / '97 4.0, plus drivetrain and body parts) and use the **Car-Part bookmarklet** to paste the table in. The live search stays wired up and reports the wall plainly in case it comes down |
| **Wrench A Part** | live | first-party JSON API — all 6 Central TX yards (both Del Valle yards, Belton, San Antonio ×2, Holland) with VIN, yard row, date set |
| **Pick-N-Pull San Antonio** | live | server-rendered inventory table (VIN/row/arrival). Independent yard, stocks back to the '70s |
| **BYOT (Waco + Bryan)** | live | open JSON API; the Disco 1/2 era hides under their literal "LAND ROVER" model bucket, so the adapter sweeps 1996–2004; other cars need a year range |
| **Row52** | live | PICK-n-PULL chain inventory (yards are far apart, so the query floor is 250 mi). Returns VIN + yard row + date set; VIN decides Series I (`SALJ`) vs II (`SALT`) |
| **FB Marketplace** | deep links + importer | login-walled; use the **bookmarklet** (grabs every visible listing off a results page) or paste the copied page text. FB's `radius` URL param is **kilometers** — the links already convert |
| **LKQ Pick Your Part** | live (needs `curl_cffi`) + importer fallback | the 6 nearest of the chain's yards within 175 mi or your radius, VIN + row/space + arrival date per car. With curl_cffi installed the passive fingerprint wall passes; without it (or if pyp.com tightens up) the inventory links + **PYP bookmarklet** are the fallback |
| **eBay Motors** | live when eBay allows + deep link | for-parts condition + real ZIP radius (`_fspt=1` combo, otherwise eBay silently ignores it). eBay runs its own intermittent bot challenge; when it fires the adapter says so and the pre-filled link below takes over |
| **Copart / IAA** | deep links | salvage auctions — where parts-grade trucks actually surface |

## What the dashboard does

- **Series I vs Series II are kept loudly distinct** — D1s are far rarer, so
  they get a gold 🏆 SERIES I badge and a highlighted card; Series II gets its
  own blue badge and filter chip. US D1 = **1994–1998 only**; a "1999
  Discovery" is almost always a Series II, so those get flagged to check the
  VIN (D1 = `SALJ…`, D2 = `SALT…`). Yard sources include VINs, which decide
  the badge definitively.
- **Sort by distance** — every listing gets a miles-from-your-ZIP figure
  (listing GPS from the Craigslist API and Wrench A Part row coordinates,
  car-part's own road miles, city lookup otherwise). Sort modes: best match /
  nearest first / newest first.
- **Recency controls** — an age filter (≤24h / 7d / 30d / 90d), "N days ago"
  on every card, and a ⏳ crush-risk badge on u-pull cars set out 60+ days
  (yards cycle stock every 30–90 days). Sources without dates fall back to
  when this tool first saw the listing, so the filter gets sharper the longer
  you use it.
- **Exact links for the hard sites** — Car-Part.com's awful form is bypassed
  entirely: one-click GET links per donor part (engine by era, transmission,
  LT230 transfer case, axles, doors, hood) land straight on distance-sorted
  your state's results (a few parts show a one-click interchange-choice page first).
  Same treatment for your nearest PYP yards, Wrench A Part
  newest-arrivals pages per yard, Pick-N-Pull SA pre-filtered to Land Rover,
  and Row52 Discovery-only.
- **NEW badges** — first-seen tracking persists in `data/state.json`; anything
  that appeared since your last session is flagged. Star keepers, hide junk.
- **Local-first ordering** — vehicles physically in a yard right now sort
  first, yards within 30 miles ahead of far ones, then newest.
- **Junkyard call list** — 21 Central TX yards (from the region pack) sorted by distance, with phones,
  inventory links, and ✓ marks on yards whose Discovery stock was verified
  Aug 2026. Some details came from directories — call before driving.
- **Presets** — Discovery (Series I & II together, distinguished by badge),
  Range Rover Classic (the best D1 mechanical donor: same V8 family, ZF box,
  coil-spring axles — but its Borg-Warner transfer case does NOT swap for the
  D1's LT230), gray-market Discovery Tdi, and **Classic Defender** (90/110/130).
  The Defender search sorts by era instead of Series: '94–'98 (300Tdi abroad,
  NAS V8 in the US — same chassis, body, R380 and LT230 as a 1995 D90 300Tdi)
  gets the gold badge; Ninety/One Ten, 200Tdi, Td5 and Puma eras are labelled;
  the 2020+ Defender, Series Land Rovers, Can-Am Defender UTVs and dealer spam
  whose description merely mentions "defender" go to noise. Yard adapters keep
  Defender models only (BYOT and Car-Part skip Defenders).

## Layout

```
server.py            # stdlib HTTP server + JSON API (port 5050 or next free)
adapters/            # one module per source; register in adapters/__init__.py
public/              # the dashboard (vanilla HTML/CSS/JS)
adapters/vehicle.py  # reads the search (make, model, years) and matches listings
regions/             # local yard packs; central_texas is the example to copy
settings.py          # the saved home ZIP
tools/build_geo.py   # rebuilds the bundled Census ZIP and city tables
data/state.json      # first-seen / starred / hidden (created on first run)
```

## Being a good citizen

Searches are cached 5 minutes per query and requests are low-volume. The
optional `curl_cffi` presents a *genuine* browser fingerprint — the same bytes
a real Chrome sends — rather than spoofing anything; interactive challenges
(Turnstile, eBay's "checking your browser") are never defeated: the adapter
reports the wall plainly and the deep links + bookmarklets carry you. Personal-use tool; keep it that way.

## Known fragilities (by design honesty)

- Craigslist's `sapi` JSON API is undocumented; if it changes shape the adapter
  falls back to scraping the static search page (fewer fields, still works).
- The Car-Part bookmarklet reads the results table by shape (8-cell rows
  starting with a year) — a layout change on their end would break it.
- The FB bookmarklet reads listing-tile `aria-label`s — an FB redesign can
  break it; the copied-text parser is the fallback.
- eBay's challenge is rate-triggered and per-IP with an unknown cooldown —
  expect the live adapter to work some runs and honestly report a challenge
  on others. Its parser reads the modern `s-card` cards (verified against a
  live SRP, Sep 2026) plus the legacy `s-item` shape for variants; a
  genuine "No exact matches found" page is reported as zero results, not an
  error.
- The PYP adapter parses `pypvi_resultRow` structure (per-vehicle URL with
  VIN, row/space, arrival `<time>`) — a pyp.com redesign breaks it, at which
  point the links + bookmarklet fallback still works.
- eBay's official Browse API (OAuth) would be the ToS-clean upgrade if the
  deep link ever stops being enough.

## License

MIT, see [LICENSE](LICENSE). The ZIP and city tables in `adapters/data` come from the
US Census Bureau (public domain).
