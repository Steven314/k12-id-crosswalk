"""Fetch raw NCES CCD Public School Universe Survey directory data into raw/.

Source: https://nces.ed.gov/ccd/files.asp (Nonfiscal, School level -- "Public
Elementary/Secondary School Universe Survey Data").

Unlike EDGE, there's no static per-year ZIP URL pattern -- filenames embed an
unpredictable release date suffix, e.g.:
    ccd_sch_029_2425_w_1a_073025.zip ccd_sch_029_2324_w_1a_073124.zip
    ccd_sch_029_2223_w_1a_083023.zip

The files.asp page itself is an Angular app with no server-rendered file list,
so the actual URLs have to come from the JSON API it calls behind the scenes
(found by reading datatables/Scripts/app/file-controller.js):
    GET
    https://nces.ed.gov/ccd/datatables/api/File/{fiscal}/{level}/{schoolYearId}/0/0/0
        fiscal=2  -> Nonfiscal level=7   -> School

schoolYearId=0 (the frontend's "no filter" default) returns every school year
NCES has ever published in one response, so a single request gets the whole
catalog instead of one request per year -- fetched once and cached to
_api_cache/catalog.json rather than re-hit on every run.

Each year can have multiple releases (preliminary, revised, final -- e.g. v.0a,
v.1a), all returned by the same API call as separate titleGroups. We always
take the highest versionOrder, i.e. NCES's most current release for that year.

The downloaded ZIP contains both a CSV and SAS/.sas7bdat files we don't need;
only the CSV is extracted into raw/<year>/. Sole exception: 2014-15 doesn't
ship a CSV at all, only a tab-separated .txt with the same columns -- we
convert it to a comma-separated .csv on extraction so every year's raw/
directory has the same shape and clean.py doesn't need to special-case a second
delimiter/extension. Raw files (both .txt and .csv, across every year) are
Windows-1252 encoded, not UTF-8 -- both paths transcode to UTF-8 on
extraction, same as PSS's fetch.py, so clean.py can read raw/<year>/*.csv
directly without worrying about encoding.
"""

import csv
import json
import tempfile
import zipfile
from pathlib import Path

import requests

RAW_DIR = Path(__file__).parent / "raw"
API_CACHE_DIR = Path(__file__).parent / "_api_cache"

SITE_BASE = "https://nces.ed.gov"
API_BASE = f"{SITE_BASE}/ccd/datatables/api/File/2/7"
SCHOOL_YEAR_ID_OFFSET = 1985

RAW_ENCODING = "cp1252"

# Bump LAST_YEAR as new releases come out. These are the calendar year a school
# year *starts* in, e.g. 2024 for 2024-25. NCES directory data is only in this
# JSON-API-backed format from 2014-15 onward -- earlier years use a different
# site layout entirely.
FIRST_YEAR = 2014
LAST_YEAR = 2024

YEAR_KEYS = [
    f"{y % 100:02d}{(y + 1) % 100:02d}" for y in range(FIRST_YEAR, LAST_YEAR + 1)
]


def _year_key_to_school_year(year_key: str) -> str:
    """ "1415" -> "2014 - 2015", matching the API's schoolYear field format."""
    return f"20{year_key[:2]} - 20{year_key[2:]}"


def _get_catalog() -> dict:
    """Fetch the full CCD files catalog (every school year NCES has ever
    published, in one response -- see module docstring), caching to
    _api_cache/catalog.json so repeated fetch.py runs don't re-hit this
    undocumented/unofficial API."""
    cache_path = API_CACHE_DIR / "catalog.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text())

    response = requests.get(
        f"{API_BASE}/0/0/0/0",
        timeout=60,
        headers={"User-Agent": "Mozilla/5.0"},
    )
    response.raise_for_status()
    payload = response.json()

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload))
    return payload


def _iter_directory_zip_urls(payload: dict):
    """Walk the API response's selectionGroups/titleGroups/elementGroups/
    componentGroups/files nesting and yield (school_year, version_order,
    zip_url) for every Directory-component data file it contains."""
    for selection_group in payload.get("selectionGroupModels", []):
        school_year = selection_group.get("schoolYear", "")
        for title_group in selection_group.get("titleGroups", []):
            version_order = title_group.get("versionOrder", -1)
            data_file_groups = (
                eg
                for eg in title_group.get("elementGroups", [])
                if eg.get("elementType") == "Data File"
            )
            directory_groups = (
                cg
                for eg in data_file_groups
                for cg in eg.get("componentGroups", [])
                if cg.get("component") == "Directory"
            )
            for component_group in directory_groups:
                for file_entry in component_group.get("files", []):
                    url = file_entry.get("fileURL", "")
                    if url.lower().endswith(".zip"):
                        yield school_year, version_order, url


def _find_directory_zip_url(catalog: dict, year_key: str) -> str | None:
    """Return the highest-versionOrder Directory data-file ZIP URL for the
    given year out of the already-fetched catalog, or None if nothing's
    published yet.

    Some years' fileURL is a site-relative path (e.g. "/ccd/data/zip/...")
    rather than absolute -- normalize to absolute either way."""
    school_year = _year_key_to_school_year(year_key)
    candidates = [
        (version_order, url)
        for sy, version_order, url in _iter_directory_zip_urls(catalog)
        if sy == school_year
    ]
    if not candidates:
        return None

    url: str

    _, url = max(candidates, key=lambda c: c[0])
    return url if url.startswith("http") else SITE_BASE + url


def _tsv_to_csv(src_path: Path, dest_path: Path) -> None:
    with (
        src_path.open(encoding=RAW_ENCODING, newline="") as src,
        dest_path.open("w", encoding="utf-8", newline="") as dest,
    ):
        writer = csv.writer(dest)
        writer.writerows(csv.reader(src, delimiter="\t"))


def _transcode_to_utf8(src_path: Path, dest_path: Path) -> None:
    text = src_path.read_bytes().decode(RAW_ENCODING, errors="replace")
    dest_path.write_text(text, encoding="utf-8")


def _fetch_one(catalog: dict, year_key: str) -> None:
    dest_dir = RAW_DIR / year_key

    if dest_dir.exists() and any(dest_dir.iterdir()):
        print(f"[{year_key}] already fetched, skipping")
        return

    zip_url = _find_directory_zip_url(catalog, year_key)
    if zip_url is None:
        print(f"[{year_key}] no directory file published yet, skipping")
        return

    dest_dir.mkdir(parents=True, exist_ok=True)

    print(f"[{year_key}] downloading {zip_url}")
    response = requests.get(zip_url, timeout=120, headers={"User-Agent": "Mozilla/5.0"})
    response.raise_for_status()

    print(f"[{year_key}] extracting")
    with tempfile.TemporaryDirectory() as staging:
        staging_dir = Path(staging)
        outer_zip = staging_dir / "outer.zip"
        outer_zip.write_bytes(response.content)
        with zipfile.ZipFile(outer_zip) as zf:
            zf.extractall(staging_dir)

        csv_files = list(staging_dir.rglob("*.csv"))
        if csv_files:
            for path in csv_files:
                _transcode_to_utf8(path, dest_dir / path.name)
        else:
            for path in staging_dir.rglob("*.txt"):
                _tsv_to_csv(path, dest_dir / f"{path.stem}.csv")

    print(f"[{year_key}] done")


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print(f"fetching {len(YEAR_KEYS)} years of CCD public school directory data")

    catalog = _get_catalog()
    for year_key in YEAR_KEYS:
        _fetch_one(catalog, year_key)

    print("all done")


if __name__ == "__main__":
    main()
