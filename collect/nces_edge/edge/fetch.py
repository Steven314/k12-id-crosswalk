"""Fetch raw NCES EDGE school geocode data into raw/.

Source: https://nces.ed.gov/programs/edge/Geographic/SchoolLocations

Static download URLs, one ZIP per school year:
    https://nces.ed.gov/programs/edge/data/EDGE_GEOCODE_PUBLICSCH_<yy1><yy2>.zip
    https://nces.ed.gov/programs/edge/data/EDGE_GEOCODE_PRIVATESCH_<yy1><yy2>.zip

Year format is the two-digit start/end of the school year, e.g. "2324" for
2023-24. Public files exist for every year (2015-16 through the most recent
release). Private files only exist for years whose second two digits are even
(2324, 2122, 1920, ...) -- NCES doesn't survey private schools every year.

The internal layout of the outer ZIP is not consistent across years: some years
nest the shapefile in a second ZIP, others ship it as a plain subfolder. All
years also include SAS/.txt data files we don't need alongside the .xlsx file
we do want. Rather than assume a fixed layout, we extract everything to a
scratch directory, then pull out only the .xlsx file(s) and the shapefile
component files (wherever they landed, nested zip or not) into
raw/<type>/<year>/, and discard the rest.
"""

import shutil
import tempfile
import zipfile
from pathlib import Path

import requests

RAW_DIR = Path(__file__).parent / "raw"

BASE_URL = "https://nces.ed.gov/programs/edge/data"

# Bump FIRST_YEAR/LAST_YEAR as new releases come out or earlier ones are found.
# These are the calendar year a school year *starts* in, e.g. 2023 for 2023-24.
FIRST_YEAR = 2015
LAST_YEAR = 2024

PUBLIC_YEARS = [
    f"{y % 100:02d}{(y + 1) % 100:02d}" for y in range(FIRST_YEAR, LAST_YEAR + 1)
]
PRIVATE_YEARS = [y for y in PUBLIC_YEARS if int(y[2:]) % 2 == 0]

# Lone exception: the 2017–18 private-school URL uses "17_18" instead of "1718"
# like every other year. Keep "1718" as the year key everywhere (raw/ dir,
# PRIVATE_YEARS) and only substitute this slug when building the download URL.
PRIVATE_URL_YEAR_OVERRIDES = {"1718": "17_18"}

SHAPEFILE_EXTENSIONS = {".shp", ".shx", ".dbf", ".prj", ".cpg", ".sbn", ".sbx"}
WANTED_EXTENSIONS = SHAPEFILE_EXTENSIONS | {".xlsx"}


def _download(url: str) -> bytes:
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.content


def _extract_all_nested_zips(root: Path) -> None:
    """Extract every ZIP under root, including ZIPs found inside other ZIPs."""
    while True:
        nested_zips = list(root.rglob("*.zip"))
        if not nested_zips:
            return
        for nested_zip in nested_zips:
            with zipfile.ZipFile(nested_zip) as zf:
                zf.extractall(nested_zip.parent)
            nested_zip.unlink()


def _collect_wanted_files(staging_dir: Path, dest_dir: Path) -> None:
    for path in staging_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in WANTED_EXTENSIONS:
            shutil.copy2(path, dest_dir / path.name)


def _fetch_one(school_type: str, year: str) -> None:
    dest_dir = RAW_DIR / school_type / year

    if dest_dir.exists() and any(dest_dir.iterdir()):
        print(f"[{school_type} {year}] already fetched, skipping")
        return

    dest_dir.mkdir(parents=True, exist_ok=True)

    url_year = year
    if school_type == "private":
        # 2017–18 has a different URL slug than the rest so we have to override
        # the typical pattern.
        url_year = PRIVATE_URL_YEAR_OVERRIDES.get(year, year)
    url = f"{BASE_URL}/EDGE_GEOCODE_{school_type.upper()}SCH_{url_year}.zip"

    print(f"[{school_type} {year}] downloading {url}")
    content = _download(url)

    print(f"[{school_type} {year}] extracting")
    with tempfile.TemporaryDirectory() as staging:
        staging_dir = Path(staging)
        outer_zip = staging_dir / "outer.zip"
        outer_zip.write_bytes(content)
        with zipfile.ZipFile(outer_zip) as zf:
            zf.extractall(staging_dir)
        outer_zip.unlink()

        _extract_all_nested_zips(staging_dir)
        _collect_wanted_files(staging_dir, dest_dir)

    print(f"[{school_type} {year}] done")


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    print(
        f"fetching {len(PUBLIC_YEARS)} public years, {len(PRIVATE_YEARS)} private years"
    )

    for year in PUBLIC_YEARS:
        _fetch_one("public", year)

    for year in PRIVATE_YEARS:
        _fetch_one("private", year)

    print("all done")


if __name__ == "__main__":
    main()
