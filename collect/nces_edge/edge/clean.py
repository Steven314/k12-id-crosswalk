"""Normalize NCES EDGE raw data from raw/ into clean/.

Output: GeoParquet is the canonical clean format, one file per school_type/year
(clean/<type>/<year>.parquet), readable directly by geopandas, duckdb-spatial,
and R sf. A DuckDB file (clean/edge.duckdb) is also built on top so downstream
projects can query across years/types with SQL instead of loading each file
separately -- it uses DuckDB's native GEOMETRY parquet support (added in 1.5,
see https://duckdb.org/2026/03/09/announcing-duckdb-150) via the `spatial`
extension. If the extension can't be installed (e.g. no network access), the
DuckDB file is skipped and a warning is printed -- GeoParquet output is
unaffected either way.

Column names and CRS drift across years (confirmed by inspecting all 2015-16
through 2024-25 releases). RENAME_MAP/DROP_COLUMNS above document the specific
column quirks; notable non-column ones:
  - 2015-16 suffixes many columns with the two-digit year (LAT1516, CNTY15,
    ...) and uses different field names for street address than every later
    year -- RENAME_MAP normalizes these.
  - 2016-17 uses SURVYEAR="2016" instead of SCHOOLYEAR="2016-2017". Rather than
    special-case the format, SCHOOL_YEAR is always derived from the year-key
    directory name (see _year_key_to_school_year). Output column is named
    SCHOOL_YEAR (not the raw SCHOOLYEAR/SURVYEAR spelling) to match CCD's and
    PSS's clean output, since all three sources are meant to be joinable.
  - Optional columns come and go across years (e.g. LEAID absent before
    2018-19, NECTA/NMNECTA dropped starting 2023-24). We don't force a fixed
    schema -- DuckDB's read_parquet(union_by_name=True) pads missing columns
    with NULL when building the combined view.
  - CRS is inconsistent: most years are EPSG:4269 (NAD83), but some (public
    2024-25, private 2019-20 and 2023-24) ship as EPSG:4326 (WGS84). We
    reproject everything to EPSG:4326 before writing GeoParquet.
  - LOCALE is a numeric-looking code ("11", "42", ...) with no label in the raw
    files. LOCALE_CODES is the small lookup table from the same EDGE page
    (https://nces.ed.gov/programs/edge/Geographic/SchoolLocations), added as a
    LOCALE_DESC column rather than fetched/scraped.
  - "M"/"N" are used as missing-data sentinels across most string columns
    (MISSING_SENTINELS); we null them out except in LOCALE, where "N" is a real
    code ("Not applicable"), not a missing marker.
"""

from pathlib import Path

import duckdb
import geopandas as gpd

RAW_DIR = Path(__file__).parent / "raw"
CLEAN_DIR = Path(__file__).parent / "clean"

TARGET_CRS = "EPSG:4326"

# Normalizes the 2015-16 column-naming outlier (and 2016-17's SURVYEAR) to the
# naming convention every other year already uses.
RENAME_MAP = {
    "LZIP4": "ZIP4",
    "PL_ZIP4": "ZIP4",
    "NCESSCH": "SCHOOL_ID",
    "PPIN": "SCHOOL_ID",
    "NAMELSAD": "NMCNTY",
    "LAT1516": "LAT",
    "LON1516": "LON",
    "STFIP15": "STFIP",
    "CNTY15": "CNTY",
    "NMCNTY15": "NMCNTY",
    "LOCALE15": "LOCALE",
    "CBSA15": "CBSA",
    "NMCBSA15": "NMCBSA",
    "CBSATYPE15": "CBSATYPE",
    "CSA15": "CSA",
    "NMCSA15": "NMCSA",
    "NECTA15": "NECTA",
    "NMNECTA15": "NMNECTA",
    "CD15": "CD",
    "SLDL15": "SLDL",
    "SLDU15": "SLDU",
    "LSTREE": "STREET",
    "LCITY": "CITY",
    "LSTATE": "STATE",
    "LZIP": "ZIP",
    "PINST": "NAME",
    "PL_ADD": "STREET",
    "PL_CIT": "CITY",
    "PL_STABB": "STATE",
    "PL_ZIP": "ZIP",
}

# Redundant/vestigial columns dropped from output (see module docstring).
# SCHOOLYEAR is dropped too -- we always replace it with a SCHOOL_YEAR column
# derived from the year-key directory name, so the raw one is redundant and
# would otherwise collide with the derived one.
DROP_COLUMNS = {"SURVYEAR", "OPSTFIPS", "SCHOOLYEAR", "NECTA", "NMNECTA"}

# "M"/"N" are NCES sentinels for missing data, used across most string columns.
# LOCALE is excluded: its "N" is a real code meaning "Not applicable" (see
# LOCALE_CODES), not a missing-data marker.
MISSING_SENTINELS = {"M", "N"}

# Urban-centric locale code legend, from
# https://nces.ed.gov/programs/edge/Geographic/SchoolLocations
LOCALE_CODES = {
    "11": "City, Large",
    "12": "City, Midsize",
    "13": "City, Small",
    "21": "Suburban, Large",
    "22": "Suburban, Midsize",
    "23": "Suburban, Small",
    "31": "Town, Fringe",
    "32": "Town, Distant",
    "33": "Town, Remote",
    "41": "Rural, Fringe",
    "42": "Rural, Distant",
    "43": "Rural, Remote",
    "N": "Not applicable",
}


def _year_key_to_school_year(year_key: str) -> str:
    """ "1516" -> "2015-2016". Only needed for 2015-16, which has no
    SCHOOL_YEAR column."""
    start, end = year_key[:2], year_key[2:]
    return f"20{start}-20{end}"


def _clean_one(school_type: str, year_dir: Path) -> Path | None:
    shp_files = list(year_dir.glob("*.shp"))
    if not shp_files:
        return None

    year_key = year_dir.name
    gdf = gpd.read_file(shp_files[0])
    gdf = gdf.rename(columns=RENAME_MAP)
    gdf = gdf.drop(columns=[c for c in DROP_COLUMNS if c in gdf.columns])

    string_cols = [
        c
        for c in gdf.select_dtypes(include=["object", "string"]).columns
        if c != "LOCALE"
    ]
    gdf[string_cols] = gdf[string_cols].replace(list(MISSING_SENTINELS), None)

    # CNTY is usually the full 5-digit state+county FIPS, but some years (e.g.
    # 2023-24 private) ship it as just the 3-digit county part -- prefix STFIP
    # so CNTY is always the full FIPS code.
    if "CNTY" in gdf.columns and "STFIP" in gdf.columns:
        short = gdf["CNTY"].str.len() == 3
        gdf.loc[short, "CNTY"] = gdf.loc[short, "STFIP"] + gdf.loc[short, "CNTY"]

    # Same issue for SLDL/SLDU (state legislative districts, lower/upper):
    # 2015-16 ships them as just the 3-digit district part (e.g. "001")
    # instead of the full state+district FIPS code (e.g. "06001") -- prefix
    # STFIP so SLDL/SLDU are always the full code.
    for col in ("SLDL", "SLDU"):
        if col in gdf.columns and "STFIP" in gdf.columns:
            short = gdf[col].str.len() == 3
            # fmt:off
            gdf.loc[short, col] = (
                gdf.loc[short, "STFIP"].astype(str) +
                gdf.loc[short, col].astype(str)
            )
            # fmt:on

    # Raw SCHOOLYEAR/SURVYEAR values are inconsistently formatted across years
    # (e.g. 2016-17 ships SURVYEAR="2016", not "2016-2017" like every other
    # year's SCHOOLYEAR) -- derive it from the year-key directory name instead
    # of trusting whatever format the raw file happens to use.
    gdf["SCHOOL_YEAR"] = _year_key_to_school_year(year_key)
    gdf["SCHOOL_TYPE"] = school_type
    gdf["LOCALE_DESC"] = gdf["LOCALE"].map(LOCALE_CODES)

    if gdf.crs is not None and str(gdf.crs) != TARGET_CRS:
        gdf = gdf.to_crs(TARGET_CRS)

    out_dir = CLEAN_DIR / school_type
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{year_key}.parquet"
    gdf.to_parquet(out_path)
    return out_path


def _build_duckdb() -> None:
    parquet_glob = str(CLEAN_DIR / "*" / "*.parquet").replace("\\", "/")
    db_path = CLEAN_DIR / "edge.duckdb"

    con = duckdb.connect(str(db_path))
    try:
        # httpfs must be installed/loaded first -- some networks firewall the
        # plain-http extension mirror, and loading httpfs makes duckdb fetch
        # extensions over https instead. If this still fails (e.g. a stricter
        # corporate firewall), the spatial extension is unavailable and the
        # except block below skips edge.duckdb entirely.
        con.install_extension("httpfs")
        con.load_extension("httpfs")
        con.install_extension("spatial")
        con.load_extension("spatial")
    except duckdb.Error as e:
        print(f"[duckdb] spatial extension unavailable ({e}), skipping edge.duckdb")
        con.close()
        db_path.unlink(missing_ok=True)
        return

    con.execute(f"""
        CREATE OR REPLACE VIEW schools AS
        SELECT * FROM read_parquet('{parquet_glob}', union_by_name=True)
    """)
    con.close()
    print(f"[duckdb] wrote {db_path}")


def main():
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    written = []
    for school_type in ("public", "private"):
        type_dir = RAW_DIR / school_type
        if not type_dir.exists():
            continue
        for year_dir in sorted(type_dir.iterdir()):
            out_path = _clean_one(school_type, year_dir)
            if out_path:
                print(f"[{school_type} {year_dir.name}] wrote {out_path}")
                written.append(out_path)

    if not written:
        raise RuntimeError("no raw shapefiles found -- run fetch.py first")

    _build_duckdb()


if __name__ == "__main__":
    main()
