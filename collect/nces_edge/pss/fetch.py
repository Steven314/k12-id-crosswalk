"""Fetch raw NCES PSS (Private School Universe Survey) directory data into raw/.

Source: https://nces.ed.gov/surveys/pss/pssdata.asp

Unlike CCD, this download page is plain server-rendered HTML (not a JS/Angular
app backed by an undocumented API) with a static, predictable per-year ZIP URL:
    https://nces.ed.gov/surveys/pss/zip/pss<yy1><yy2>_pu_csv.zip

PSS is biennial -- like EDGE's private-school geocode data, it only exists for
years whose second two digits are even (1314, 1516, 1718, 1920, 2122, ...),
since NCES doesn't survey private schools every year.

CSV downloads are only available from 2013-14 onward; earlier years only ship
SAS7BDAT/SPSS/plain-text formats, which we don't parse.

If a year within FIRST_YEAR..LAST_YEAR 404s (e.g. LAST_YEAR was bumped ahead
of NCES's actual next release), it's skipped with a message rather than
treated as an error.
"""

import tempfile
import zipfile
from pathlib import Path

import requests

RAW_DIR = Path(__file__).parent / "raw"

BASE_URL = "https://nces.ed.gov/surveys/pss/zip"

# Raw CSVs ship as Windows-1252 (some years contain cp1252-only characters,
# e.g. curly apostrophes, not valid UTF-8) -- transcoded to UTF-8 on fetch so
# clean.py can read them directly.
RAW_ENCODING = "cp1252"

# Bump LAST_YEAR as new releases come out. These are the calendar year a
# school year *starts* in, e.g. 2021 for 2021-22. CSV downloads only exist
# from 2013-14 onward.
FIRST_YEAR = 2013
LAST_YEAR = 2021

YEAR_KEYS = [
    f"{y % 100:02d}{(y + 1) % 100:02d}"
    for y in range(FIRST_YEAR, LAST_YEAR + 1)
    if (y + 1) % 100 % 2 == 0
]


def _fetch_one(year_key: str) -> None:
    dest_dir = RAW_DIR / year_key

    if dest_dir.exists() and any(dest_dir.iterdir()):
        print(f"[{year_key}] already fetched, skipping")
        return

    url = f"{BASE_URL}/pss{year_key}_pu_csv.zip"

    print(f"[{year_key}] downloading {url}")
    response = requests.get(url, timeout=120, headers={"User-Agent": "Mozilla/5.0"})
    if response.status_code == 404:
        print(f"[{year_key}] not published yet, skipping")
        return
    response.raise_for_status()

    dest_dir.mkdir(parents=True, exist_ok=True)

    print(f"[{year_key}] extracting")
    with tempfile.TemporaryDirectory() as staging:
        staging_dir = Path(staging)
        outer_zip = staging_dir / "outer.zip"
        outer_zip.write_bytes(response.content)
        with zipfile.ZipFile(outer_zip) as zf:
            zf.extractall(staging_dir)

        for csv_path in staging_dir.rglob("*.csv"):
            text = csv_path.read_bytes().decode(RAW_ENCODING, errors="replace")
            (dest_dir / csv_path.name).write_text(text, encoding="utf-8")

    print(f"[{year_key}] done")


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print(f"fetching {len(YEAR_KEYS)} years of PSS private school directory data")

    for year_key in YEAR_KEYS:
        _fetch_one(year_key)

    print("all done")


if __name__ == "__main__":
    main()
