"""Rebuild adapters/data/*.csv.gz from the US Census gazetteer (public domain).

    python tools/build_geo.py <folder holding the two unzipped .txt files>

Files: 2025_Gaz_zcta_national.txt and 2025_Gaz_place_national.txt, from
https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2025_Gazetteer/
"""
import csv
import gzip
import io
import math
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "adapters" / "data"
SUFFIX = re.compile(
    r" (CDP|city|town|village|borough|municipality|city and borough|comunidad|zona urbana|"
    r"(consolidated|metro|unified|metropolitan|urban county)[ a-z]*government.*)( \(balance\))?$")


def rows(folder: Path, kind: str):
    path = next(folder.glob(f"*_Gaz_{kind}_national.txt"))
    with path.open(encoding="utf-8-sig") as f:
        yield from csv.DictReader(f, delimiter="|")


def write(name: str, data) -> None:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(data)
    # mtime=0 keeps the file identical when the data is
    (OUT / name).write_bytes(gzip.compress(buf.getvalue().encode("utf-8"), 9, mtime=0))
    print(name, (OUT / name).stat().st_size, "bytes")


if __name__ == "__main__":
    src = Path(sys.argv[1])
    OUT.mkdir(exist_ok=True)
    write("zips.csv.gz", sorted(
        (r["GEOID"], f"{float(r['INTPTLAT']):.4f}", f"{float(r['INTPTLONG']):.4f}") for r in rows(src, "zcta")))
    places = []
    for r in rows(src, "place"):
        name = SUFFIX.sub("", r["NAME"].replace(" (balance)", "")).strip()
        radius_mi = math.sqrt(float(r["ALAND_SQMI"] or 0) / math.pi)
        places.append((r["USPS"], name, f"{float(r['INTPTLAT']):.4f}", f"{float(r['INTPTLONG']):.4f}", f"{radius_mi:.1f}"))
    write("places.csv.gz", sorted(places))
