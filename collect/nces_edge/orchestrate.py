"""Runs source fetch/clean scripts, individually, for several sources, or all
together. Also builds the final combined cross-source view (see combine()).

Add an entry to FETCHERS/CLEANERS as each new source's scripts come online.

Usage:
    python orchestrate.py fetch [source ...]   # default: all python
    orchestrate.py clean [source ...] python orchestrate.py combine python
    orchestrate.py all [source ...]     # fetch + clean + combine
"""

import sys
from pathlib import Path

import duckdb

from .ccd.clean import main as clean_ccd
from .ccd.fetch import main as fetch_ccd
from .edge.clean import main as clean_edge
from .edge.fetch import main as fetch_edge
from .pss.clean import main as clean_pss
from .pss.fetch import main as fetch_pss

FETCHERS = {"edge": fetch_edge, "ccd": fetch_ccd, "pss": fetch_pss}
CLEANERS = {"edge": clean_edge, "ccd": clean_ccd, "pss": clean_pss}

ROOT_DIR = Path(__file__).parent
COMBINED_DB_PATH = ROOT_DIR / "combined.duckdb"


def run(step: str, sources: list[str]) -> None:
    steps = {"fetch": FETCHERS, "clean": CLEANERS}[step]
    targets = steps if sources == ["all"] else {s: steps[s] for s in sources}
    for fn in targets.values():
        fn()


def combine() -> None:
    """Join EDGE (the base -- every school's geocode, public and private) with
    CCD's public-school directory columns and PSS's private-school directory
    columns, keyed on SCHOOL_ID + school year, into one `schools` view in
    combined.duckdb. Also builds `school_directory`, a curated/renamed subset
    of `schools` for downstream consumption.

    Two columns collide by name across sources and are dropped from the
    non-EDGE side (EDGE's version is kept) rather than silently overwritten:
      - LEAID: both EDGE (public) and CCD carry it.
      - CNTY: both EDGE (private) and PSS carry it (5-digit county FIPS).
    Everything else is disjoint by construction (CCD/PSS were already
    normalized to non-colliding names like SCH_NAME/LSTREET1/... against EDGE's
    NAME/STREET/...).
    """
    edge_public = str(ROOT_DIR / "edge" / "clean" / "public" / "*.parquet").replace(
        "\\", "/"
    )
    edge_private = str(ROOT_DIR / "edge" / "clean" / "private" / "*.parquet").replace(
        "\\", "/"
    )
    ccd_glob = str(ROOT_DIR / "ccd" / "clean" / "*.parquet").replace("\\", "/")
    pss_glob = str(ROOT_DIR / "pss" / "clean" / "*.parquet").replace("\\", "/")

    con = duckdb.connect(str(COMBINED_DB_PATH))
    con.execute(f"""
        CREATE OR REPLACE VIEW schools AS
        SELECT *
        FROM read_parquet('{edge_public}', union_by_name=true) edge
        LEFT JOIN read_parquet('{ccd_glob}', union_by_name=true) ccd
            USING (SCHOOL_ID, SCHOOL_YEAR)

        UNION ALL BY NAME

        SELECT *
        FROM read_parquet('{edge_private}', union_by_name=true) edge
        LEFT JOIN read_parquet('{pss_glob}', union_by_name=true) pss
            USING (SCHOOL_ID, SCHOOL_YEAR)
    """)
    con.execute("""
        CREATE OR REPLACE VIEW school_directory AS
        SELECT
            school_year AS school_year,
            school_id AS nces_school_id,
            st_schid AS state_school_id,
            name AS nces_name,
            lea_name AS lea_name,
            school_type AS public_private,
            sch_type_text AS school_type_detail,
            level AS school_level,
            street AS street_address,
            city AS city,
            state AS state_abbr,
            zip AS zip,
            stfip AS state_fips,
            cnty AS fips,
            nmcnty AS county_name,
            locale AS locale,
            locale_desc AS locale_desc,
            lat AS latitude,
            lon AS longitude,
            geometry AS geometry,
            cbsa AS cbsa,
            nmcbsa AS cbsa_desc,
            cbsatype AS cbsa_type,
            cd AS congressional_district,
            sldl AS state_legislature_lower,
            sldu AS state_legislature_upper,
            low_grade AS low_grade,
            high_grade AS high_grade
        FROM schools
        ORDER BY st_schid, school_year
    """)
    con.close()
    print(f"[duckdb] wrote {COMBINED_DB_PATH}")


def main() -> None:
    action = sys.argv[1] if len(sys.argv) > 1 else "all"
    sources = sys.argv[2:] or ["all"]

    if action in ("fetch", "all"):
        run("fetch", sources)
    if action in ("clean", "all"):
        run("clean", sources)
    if action in ("combine", "all"):
        combine()


if __name__ == "__main__":
    main()
