"""Normalize NCES PSS private school directory data from raw/ into clean/.

Output: one Parquet file per year, plus a DuckDB file with a `schools` view
over all of them -- same pattern as ../edge/clean.py (EDGE) and ../ccd/clean.py.
"""

from pathlib import Path

import duckdb

RAW_DIR = Path(__file__).parent / "raw"
CLEAN_DIR = Path(__file__).parent / "clean"

# DuckDB's CSV dialect sniffer fails on some years' files -- passing these
# explicitly skips sniffing instead of fighting it, same as CCD's clean.py.
CSV_READ_OPTS = ", ".join(
    [
        "all_varchar=true",
        "delim=','",
        "quote='\"'",
        "escape='\"'",
        "null_padding=true",
        "ignore_errors=true",
        "strict_mode=false",
    ]
)

# Grade-offered Yes/No flags, PSS's raw P135/P145/.../P295 items (every 10th
# item in that block; the ones between are enrollment counts, not flags).
GRADE_LEVELS = ["UG", "PK", "KG", "TKG", "T1", *map(str, range(1, 12 + 1))]

PVARS = [f"P{x}5" for x in range(13, 13 + len(GRADE_LEVELS))]

GRADE_OFFERED_COLUMNS = {p: f"G_{g}_OFFERED" for p, g in zip(PVARS, GRADE_LEVELS)}

GRADE_OFFERED_COLUMN_REGEX = "^G_.*_OFFERED$"

# K-12 only, in ascending order -- used to derive LOW_GRADE/HIGH_GRADE from
# the (much noisier) G_*_OFFERED flags, which also cover UG/PK/TKG/T1.
# Those non-K-12 levels are deliberately excluded here.
K12_GRADE_LEVELS = ["KG", *map(str, range(1, 12 + 1))]
K12_OFFERED_COLUMNS = [f"G_{g}_OFFERED" for g in K12_GRADE_LEVELS]

# Allowlist of directory/location columns to keep -- PSS's raw file is ~400
# columns wide, mostly sampling weights and survey items we don't want.
KEEP_COLUMNS = {
    "PPIN",
    "PINST",
    "LEVEL",
    "LEVEL2",
    *PVARS,
}

# Output column -> candidate source columns, preference order first-to-last.
# Missing candidates in a given year (e.g. LEVEL2 pre-2019-20) are dropped.
COALESCE_COLUMNS = {"LEVEL": ["LEVEL2", "LEVEL"]}

# Output columns in COALESCE_COLUMNS whose coalesced raw codes get replaced
# with human-readable labels via a CASE expression.
CODE_LABELS = {
    "LEVEL": {
        "1": "Elementary/Middle",
        "2": "Secondary/High",
        "3": "Combined/Other",
    },
}

# Canonical name -> raw-name prefix, for columns that carry a trailing year
# suffix (e.g. "ULOCALE22", "LOGR2020"). Matched by stripping trailing digits.
SUFFIXED_COLUMN_PREFIXES = {
    "ULOCALE",
    "SLDLST",
    "SLDUST",
    "STCD",
}

RENAME_MAP = {
    "PPIN": "SCHOOL_ID",
    "PINST": "SCH_NAME",
    **GRADE_OFFERED_COLUMNS,
}


def _canonical_name(raw_name: str) -> str:
    """Uppercase and strip a trailing year suffix from columns that carry
    one, e.g. "ulocale22" -> "ULOCALE", "LOGR2020" -> "LOGR"."""
    name = raw_name.upper()
    stripped = name.rstrip("0123456789")
    if stripped in SUFFIXED_COLUMN_PREFIXES:
        return stripped
    return name


def _coalesce_expr(cols: list[str]) -> str:
    """Build a COALESCE(...) expression preferring earlier cols."""
    return "COALESCE(" + ", ".join(cols) + ")"


def _case_expr(expr: str, labels: dict[str, str]) -> str:
    """Build a SQL CASE expression mapping expr's coded values to labels,
    e.g. {"1": "Elementary"} -> CASE "LEVEL" WHEN '1' THEN 'Elementary' ... END."""
    whens = " ".join(f"WHEN '{code}' THEN '{label}'" for code, label in labels.items())
    return f"CASE {expr} {whens} END"


def _year_key_to_school_year(year_key: str) -> str:
    """ "1314" -> "2013-2014", matching EDGE's/CCD's SCHOOL_YEAR format."""
    return f"20{year_key[:2]}-20{year_key[2:]}"


def _grade_range_wrap(inner_sql: str) -> str:
    """Wrap a query producing G_*_OFFERED boolean columns with an outer
    SELECT that derives LOW_GRADE/HIGH_GRADE from the K-12 subset of them
    (see K12_OFFERED_COLUMNS) and drops all the G_*_OFFERED flags (see
    GRADE_OFFERED_COLUMNS) from the final output. Builds a list of
    {grade, offered} structs in K12_GRADE_LEVELS' ascending order, filters to
    the offered ones, and takes the first/last -- no ordinal<->label
    round-trip needed since the list is already ordered."""
    grade_structs = ", ".join(
        f"{{'g': '{g}', 'o': {c}}}"
        for g, c in zip(K12_GRADE_LEVELS, K12_OFFERED_COLUMNS)
    )
    exclude_cols = ", ".join(["GRADES_OFFERED", *GRADE_OFFERED_COLUMNS.values()])
    return f"""
        SELECT * EXCLUDE ({exclude_cols}),
            GRADES_OFFERED[1].g AS LOW_GRADE,
            GRADES_OFFERED[-1].g AS HIGH_GRADE
        FROM (
            SELECT *,
                list_filter([{grade_structs}], x -> x.o) AS GRADES_OFFERED
            FROM ({inner_sql})
        )
    """


def join_as(cols: dict[str, str]):
    """Join a dict of old->new column names into a SQL SELECT list."""
    out = []

    for old, new in cols.items():
        if old == new:
            out.append(old)
        else:
            out.append(f"{old} AS {new}")

    return ", ".join(out)


def _clean_one(con: duckdb.DuckDBPyConnection, year_dir: Path) -> Path | None:
    raw_path = next(year_dir.glob("*.csv"), None)
    if raw_path is None:
        return None

    year_key = year_dir.name
    raw_path_sql = str(raw_path).replace("\\", "/")

    output_path = CLEAN_DIR / f"{year_key}.parquet"
    output_path_sql = str(output_path).replace("\\", "/")

    raw_columns = [
        row[0]
        for row in con.execute(
            f"DESCRIBE SELECT * FROM read_csv('{raw_path_sql}', {CSV_READ_OPTS})"
        ).fetchall()
    ]

    # Renaming Columns
    renamed_columns: dict[str, str] = {}
    for c in raw_columns:
        canonical = _canonical_name(c)
        if canonical in KEEP_COLUMNS:
            renamed_columns[c] = RENAME_MAP.get(canonical, canonical)

    select_cols = join_as(renamed_columns)

    # Coalesce Columns
    new_col_names = set(renamed_columns.values())
    modified_cols = set()
    coalesce_expr_parts = {}
    for new_name, candidates in COALESCE_COLUMNS.items():
        available = set(candidates).intersection(new_col_names)

        if not available:
            continue

        col_exists = sorted(available, key=candidates.index)

        modified_cols.update(col_exists)

        expr = _coalesce_expr(col_exists)

        # Replace codes with human-readable labels.
        if new_name in CODE_LABELS:
            expr = _case_expr(expr, CODE_LABELS[new_name])

        coalesce_expr_parts[expr] = new_name

    coalesce_exprs = join_as(coalesce_expr_parts)

    # Exclude columns which are being modified.
    modified_cols.update(set(GRADE_OFFERED_COLUMNS.values()))
    exclude_cols = ", ".join(modified_cols)

    sql = f"""
        SELECT
            * EXCLUDE ({exclude_cols}),
            COLUMNS('{GRADE_OFFERED_COLUMN_REGEX}') = '1',
            {coalesce_exprs}
        FROM (
            SELECT
                {select_cols},
                SCHOOL_YEAR: '{_year_key_to_school_year(year_key)}'
                -- PSS has no NCES-assigned ST_SCHID (unlike CCD/EDGE) -- left
                -- unset here, so union_by_name pads it with NULL when joined
                -- into combined.duckdb, matching the old crosswalk's
                -- convention of a blank state ID for private schools.
            FROM read_csv('{raw_path_sql}', {CSV_READ_OPTS})
        )
    """

    con.execute(
        f"COPY ({_grade_range_wrap(sql)}) TO '{output_path_sql}' (FORMAT PARQUET)"
    )

    return output_path


def _build_duckdb() -> None:
    parquet_glob = str(CLEAN_DIR / "*.parquet").replace("\\", "/")
    db_path = CLEAN_DIR / "pss.duckdb"

    con = duckdb.connect(str(db_path))
    con.execute(f"""
        CREATE OR REPLACE VIEW schools AS
        SELECT * FROM read_parquet('{parquet_glob}', union_by_name=True)
    """)
    con.close()
    print(f"[duckdb] wrote {db_path}")


def main():
    if not RAW_DIR.exists():
        raise RuntimeError("no raw data found -- run fetch.py first")

    CLEAN_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect()

    written = []
    for year_dir in sorted(RAW_DIR.iterdir()):
        if not year_dir.is_dir():
            continue
        out_path = _clean_one(con, year_dir)
        if out_path:
            print(f"[{year_dir.name}] wrote {out_path}")
            written.append(out_path)

    con.close()

    if not written:
        raise RuntimeError("no raw files found -- run fetch.py first")

    _build_duckdb()


if __name__ == "__main__":
    main()
