"""Normalize NCES CCD public school directory data from raw/ into clean/.

Output: one Parquet file per year (clean/<year>.parquet), plus a DuckDB file
(clean/ccd.duckdb) with a `schools` view over all of them -- same pattern as
../edge/clean.py (EDGE) and ../pss/clean.py (PSS).

Quirks specific to CCD, handled below:
- 2014-15/2015-16 use different column names than 2016-17 onward (STABR vs ST;
  unprefixed grade flags like G1OFFERED vs G_1_OFFERED) -- normalized by
  RENAME_MAP. KEEP_COLUMNS is checked against the renamed name, so
  2014-15/2015-16-only columns with no later equivalent (SURVYEAR, SEANAME,
  BIES, VIRTUAL) are dropped simply by not being in it.
- G_*_OFFERED grade flags are coded inconsistently across years (Y/N, then
  Yes/No, then Yes/No/"Not reported") -- cast to BOOLEAN in one shot via
  TRY_CAST(COLUMNS(...)), which also turns "Not reported" into NULL.
- ST_LEAID/SCHID/ST_SCHID are truncated in 2014-15 and 2015-16 relative to
  2016-17+ (e.g. missing their "<ST>-" or <FIPST> prefix -- confirmed against
  matching OH records across years). ID_COLUMN_FIXUPS reconstructs the 2016-17+
  format from the already-present ST/FIPST columns.
- MSTREET*/MCITY/... (mailing address, can be a PO Box) vs LSTREET*/LCITY/...
  (physical location address, what EDGE's lat/lon corresponds to) are kept
  separate, not merged.
- SCHOOL_YEAR is always derived from the year-key directory name (e.g. "1415"
  -> "2014-2015"), not trusted from the raw file, for consistency with EDGE's
  clean.py. NCESSCH is renamed to SCHOOL_ID to match EDGE's output column,
  since the two sources are meant to be joinable.
"""

from pathlib import Path

import duckdb

RAW_DIR = Path(__file__).parent / "raw"
CLEAN_DIR = Path(__file__).parent / "clean"

# Explicit CSV dialect -- DuckDB's sniffer fails outright on some years'
# files even though they're well-formed. null_padding/ignore_errors tolerate
# the occasional ragged row NCES ships.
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

GRADE_LEVELS = [str(x) for x in range(1, 13 + 1)]
OLD_GRADE_LEVELS = [f"G{g}OFFERED" for g in GRADE_LEVELS]
NEW_GRADE_LEVELS = [f"G_{g}_OFFERED" for g in GRADE_LEVELS]

# K-12 only, in ascending order -- used to derive LOW_GRADE/HIGH_GRADE from
# the (much noisier) G_*_OFFERED flags, which also cover PK/UG/AE/13 and,
# for PSS, TKG/T1. Those non-K-12 levels are deliberately excluded here.
# Note GRADE_LEVELS runs 1-13 (CCD's raw G13OFFERED, distinct from ungraded/
# G_UG_OFFERED) -- grade 13 is excluded here since it's not K-12.
K12_GRADE_LEVELS = ["KG", *GRADE_LEVELS[:-1]]
K12_OFFERED_COLUMNS = [f"G_{g}_OFFERED" for g in K12_GRADE_LEVELS]

# Every G_*_OFFERED flag kept through KEEP_COLUMNS -- all dropped from the
# final output once LOW_GRADE/HIGH_GRADE are derived from them.
ALL_OFFERED_COLUMNS = [
    "G_PK_OFFERED",
    *K12_OFFERED_COLUMNS,
    "G_13_OFFERED",
    "G_UG_OFFERED",
    "G_AE_OFFERED",
]

RENAME_MAP = {
    "STABR": "ST",
    "NCESSCH": "SCHOOL_ID",
    "PKOFFERED": "G_PK_OFFERED",
    "KGOFFERED": "G_KG_OFFERED",
    # shorthand for grades 1 to 13
    **{old: new for old, new in zip(OLD_GRADE_LEVELS, NEW_GRADE_LEVELS)},
    "AEOFFERED": "G_AE_OFFERED",
    "UGOFFERED": "G_UG_OFFERED",
}

# Other Yes/No/Y/N-coded columns (with "Not applicable"/"Not reported" as a
# third value, same as the grade-offered columns) that aren't G_*_OFFERED but
# get the same BOOLEAN treatment.
OTHER_BOOLEAN_COLUMNS = {
    "OUT_OF_STATE_FLAG",
    "RECON_STATUS",
    "CHARTER_TEXT",
    "NOGRADES",
}

BOOLEAN_COLUMN_REGEX = "^(G_.*_OFFERED|" + "|".join(OTHER_BOOLEAN_COLUMNS) + ")$"


def _is_boolean_column(name: str) -> bool:
    return (
        name.startswith("G_") and name.endswith("_OFFERED")
    ) or name in OTHER_BOOLEAN_COLUMNS


# Allowlist of columns to keep, checked against the renamed (post-RENAME_MAP)
# name -- same pattern as ../pss/clean.py. Notably excludes mailing-address
# columns (location address is kept instead) and LEAID (dropped in favor of
# EDGE's LEAID when the two sources are joined in orchestrate.py); SCHOOL_YEAR
# is excluded too since it's always replaced by a derived one (see
# _year_key_to_school_year).
KEEP_COLUMNS = {
    "FIPST",
    "ST",
    "STATENAME",
    "LEA_NAME",
    "ST_LEAID",
    "SCHOOL_ID",
    "ST_SCHID",
    "SCHID",
    "SCH_TYPE_TEXT",
    "SCH_TYPE",
    "NOGRADES",
    "G_PK_OFFERED",
    "G_KG_OFFERED",
    *NEW_GRADE_LEVELS,
    "G_UG_OFFERED",
    "G_AE_OFFERED",
    "LEVEL",
    "IGOFFERED",
}

# year_key -> {output column: SQL expression reconstructing the 2016-17+
# format}, for the truncated ST_LEAID/SCHID/ST_SCHID (see module docstring).
ID_COLUMN_FIXUPS = {
    "1415": {
        "ST_LEAID": "ST || '-' || ST_LEAID",
        "SCHID": "FIPST || SCHID",
        "ST_SCHID": "ST || '-' || ST_LEAID || '-' || ST_SCHID",
    },
    "1516": {
        "ST_LEAID": "ST || '-' || ST_LEAID",
        "SCHID": "FIPST || SCHID",
        "ST_SCHID": "ST || '-' || ST_SCHID",
    },
}


def _quote(identifier: str) -> str:
    """Wrap a column name in double quotes for use as a SQL identifier."""
    return f'"{identifier}"'


def _grade_range_wrap(inner_sql: str) -> str:
    """Wrap a query producing G_*_OFFERED boolean columns with an outer
    SELECT that derives LOW_GRADE/HIGH_GRADE from the K-12 subset of them
    (see K12_OFFERED_COLUMNS) and drops all the G_*_OFFERED flags (see
    ALL_OFFERED_COLUMNS) from the final output. Builds a list of
    {grade, offered} structs in K12_GRADE_LEVELS' ascending order, filters to
    the offered ones, and takes the first/last -- no ordinal<->label
    round-trip needed since the list is already ordered."""
    grade_structs = ", ".join(
        f"{{'g': '{g}', 'o': {_quote(c)}}}"
        for g, c in zip(K12_GRADE_LEVELS, K12_OFFERED_COLUMNS)
    )
    exclude_cols = ", ".join(
        [_quote(c) for c in ["GRADES_OFFERED", *ALL_OFFERED_COLUMNS]]
    )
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


def _year_key_to_school_year(year_key: str) -> str:
    """ "1415" -> "2014-2015", matching EDGE's SCHOOLYEAR format."""
    return f"20{year_key[:2]}-20{year_key[2:]}"


def _clean_one(con: duckdb.DuckDBPyConnection, year_dir: Path) -> Path | None:
    raw_path = next(year_dir.glob("*.csv"), None)
    if raw_path is None:
        return None

    year_key = year_dir.name
    raw_path_sql = str(raw_path).replace("\\", "/")

    raw_columns = [
        str(row[0])
        for row in con.execute(
            f"DESCRIBE SELECT * FROM read_csv('{raw_path_sql}', {CSV_READ_OPTS})"
        ).fetchall()
    ]
    kept_columns = [
        (c, RENAME_MAP.get(c, c))
        for c in raw_columns
        if RENAME_MAP.get(c, c) in KEEP_COLUMNS
    ]
    select_cols = ", ".join(
        f"{_quote(c)} AS {_quote(out_name)}" for c, out_name in kept_columns
    )
    boolean_cols = [n for _, n in kept_columns if _is_boolean_column(n)]

    id_fixups = ID_COLUMN_FIXUPS.get(year_key, {})
    exclude_cols = ", ".join(_quote(c) for c in [*boolean_cols, *id_fixups])
    id_fixup_cols = ", ".join(f"{expr} AS {_quote(c)}" for c, expr in id_fixups.items())

    # Drop the columns being rewritten, then re-add boolean-cast and (for
    # 2014-15/2015-16) reconstructed-ID versions.
    projection = [
        f"* EXCLUDE ({exclude_cols})",
        f"TRY_CAST(COLUMNS('{BOOLEAN_COLUMN_REGEX}') AS BOOLEAN)",
    ]
    if id_fixup_cols:
        projection.append(id_fixup_cols)

    out_path = CLEAN_DIR / f"{year_key}.parquet"
    out_path_sql = str(out_path).replace("\\", "/")

    inner_sql = f"""
        SELECT {", ".join(projection)}
        FROM (
            SELECT
                {select_cols},
                '{_year_key_to_school_year(year_key)}' AS SCHOOL_YEAR
            FROM read_csv('{raw_path_sql}', {CSV_READ_OPTS})
        )
    """

    con.execute(f"""
        COPY ({_grade_range_wrap(inner_sql)})
        TO '{out_path_sql}' (FORMAT PARQUET)
    """)

    return out_path


def _build_duckdb() -> None:
    parquet_glob = str(CLEAN_DIR / "*.parquet").replace("\\", "/")
    db_path = CLEAN_DIR / "ccd.duckdb"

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
