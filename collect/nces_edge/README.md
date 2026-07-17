# nces-edge

Public (and, where available, private) school point locations from the NCES EDGE
(Education Demographic and Geographic Estimates) program. Intended for use as a git
submodule in downstream reports and analyses.

## Structure

Each data source gets its own directory containing a fetch script, a clean script, and
`raw/`/`clean/` data folders:

```
<repo>/
  edge/
    fetch.py
    clean.py
    raw/
    clean/
  <other-source>/
    ...
  orchestrate.py   # runs fetch/clean for one, several, or all sources
```

- `raw/` — data as downloaded from the source, unmodified
- `clean/` — normalized output (format is a per-source decision — csv/parquet/etc.)
- `orchestrate.py` — runs each source's fetch/clean scripts; add an entry to
  `FETCHERS`/`CLEANERS` as each new source comes online

## Usage

```bash
just fetch          # fetch all sources
just fetch edge  # fetch one source
just clean          # clean all sources
just all            # fetch + clean everything, run manually -- not automated/scheduled
```

## Sources

### edge — NCES EDGE school geocodes

- **URL/endpoint:** Static ZIP per school year, no API:
  - Public: `https://nces.ed.gov/programs/edge/data/EDGE_GEOCODE_PUBLICSCH_<yy1><yy2>.zip`
  - Private: `https://nces.ed.gov/programs/edge/data/EDGE_GEOCODE_PRIVATESCH_<yy1><yy2>.zip`
  - Year format is the two-digit start/end of the school year, e.g. `2324` for 2023-24.
- **Auth:** none.
- **Rate limits:** none known; these are static files served directly by nces.ed.gov.
- **Refresh notes:**
  - Public files exist for every school year (currently 2015-16 through 2024-25).
  - Private files only exist for years where the *second* two digits are even (e.g.
    `2324`, `2122`, `1920`) — NCES doesn't survey private schools every year, so there's
    no `EDGE_GEOCODE_PRIVATESCH_2425`. Private-school data also isn't usable for the
    analysis this repo was originally built for, so it's fetched for completeness but
    may not be cleaned/prioritized the same way as public.
  - Lone URL exception: the 2017-18 private file uses `17_18` instead of `1718` in its
    filename (`EDGE_GEOCODE_PRIVATESCH_17_18.zip`). `fetch.py` keeps `1718` as the year
    key everywhere else and only swaps in this slug when building that one download URL.
  - Outer ZIP contents aren't consistent across years: some years nest the shapefile
    in a second ZIP, others ship it as a plain subfolder, and all years also include
    SAS/`.txt` data files we don't need alongside the `.xlsx` file we do want.
    `fetch.py` extracts everything to a scratch dir, recursively unpacks any nested
    ZIPs it finds, then copies out only the `.xlsx` file and shapefile component files
    (`.shp`/`.shx`/`.dbf`/`.prj`/`.cpg`/`.sbn`/`.sbx`) into `raw/<type>/<year>/`,
    discarding the rest.
  - Output format: GeoParquet is the canonical `clean/` output (per school_type/year);
    a DuckDB file is also built on top of it using DuckDB's native `GEOMETRY` type
    (added in [DuckDB 1.5](https://duckdb.org/2026/03/09/announcing-duckdb-150)) so
    downstream projects can query across years with SQL without loading each file.
  - Column names and CRS drift across years — confirmed by inspecting every 2015-16
    through 2024-25 release. 2015-16 suffixes many columns with the two-digit year
    (`LAT1516`, `CNTY15`, ...) and uses different field names than every later year;
    2016-17 uses `SURVYEAR` instead of `SCHOOLYEAR`, formatted as just `"2016"` rather
    than `"2016-2017"`; optional columns (`LEAID`, `NECTA`/`NMNECTA`, `CNTY`/`NMCNTY`)
    come and go; CRS is mostly EPSG:4269 (NAD83) but a few years ship as EPSG:4326
    (WGS84). `clean.py` normalizes column names via a rename map, always derives
    `SCHOOL_YEAR` from the year-key directory name (never the raw column, to avoid the
    2016-17 format inconsistency and to match CCD's/PSS's `SCHOOL_YEAR` column for
    joins), reprojects everything to EPSG:4326, and lets DuckDB's
    `read_parquet(union_by_name=True)` pad any still-missing columns with NULL when
    building the combined `schools` view.
  - Installing the DuckDB `spatial` extension can fail behind some firewalls over
    plain HTTP; installing/loading `httpfs` first (as `clean.py` does, via
    `con.install_extension()`/`con.load_extension()`) makes DuckDB fetch extensions
    over HTTPS instead, which resolved it in testing. If it still fails (stricter
    corporate firewall), install `httpfs` manually once:
    `python -c "import duckdb; duckdb.connect().install_extension('httpfs')"`. If the
    extension still can't install, `clean.py` skips `edge.duckdb` and prints a warning
    — GeoParquet output is unaffected either way.

### ccd — NCES CCD public school directory

- **URL/endpoint:** No static per-year URL. Filenames embed an unpredictable release
  date suffix (e.g. `ccd_sch_029_2425_w_1a_073025.zip`), so the actual URLs come from
  the undocumented JSON API behind
  [nces.ed.gov/ccd/files.asp](https://nces.ed.gov/ccd/files.asp):
  `GET https://nces.ed.gov/ccd/datatables/api/File/2/7/{schoolYearId}/0/0/0`.
  `schoolYearId=0` returns every published school year in one response, so `fetch.py`
  hits it once and caches the result to `_api_cache/catalog.json` rather than re-hitting
  it on every run.
- **Auth:** none.
- **Rate limits:** none known, but treated politely via the catalog cache above.
- **Refresh notes:**
  - Covers 2014-15 onward; earlier years use a different site layout NCES's JSON API
    doesn't cover.
  - Each year can have multiple releases (preliminary, revised, final); `fetch.py`
    always takes the highest `versionOrder`.
  - The downloaded ZIP contains both a CSV and SAS/`.sas7bdat` files; only the CSV is
    kept. 2014-15 ships a tab-separated `.txt` instead of a CSV — converted to
    comma-separated on extraction so every year's `raw/` looks the same to `clean.py`.
  - Raw files are Windows-1252 encoded; transcoded to UTF-8 on extraction, same as PSS.
  - `clean.py` normalizes 2014-15/2015-16's older column names (`STABR` vs `ST`,
    unprefixed `G1OFFERED` vs `G_1_OFFERED`) via a rename map, and reconstructs those
    two years' truncated `ST_LEAID`/`SCHID`/`ST_SCHID` (missing their state/FIPS prefix
    relative to 2016-17+) from the already-present `ST`/`FIPST` columns.
  - `SCHOOL_ID` (renamed from `NCESSCH`) and `SCHOOL_YEAR` (always derived from the
    year-key directory name, never trusted from the raw file) match EDGE's columns of
    the same name, since the two sources are meant to be joined.

### pss — NCES PSS private school directory

- **URL/endpoint:** Static ZIP per school year, no API:
  `https://nces.ed.gov/surveys/pss/zip/pss<yy1><yy2>_pu_csv.zip`.
- **Auth:** none.
- **Rate limits:** none known; static files served directly by nces.ed.gov.
- **Refresh notes:**
  - Biennial, like EDGE's private-school geocode data — only exists for years whose
    *second* two digits are even (`1314`, `1516`, ..., `2122`).
  - CSV downloads only exist from 2013-14 onward; earlier years only ship
    SAS7BDAT/SPSS/plain-text formats, which aren't parsed.
  - Raw CSVs are Windows-1252 encoded (some years use cp1252-only characters like curly
    apostrophes); transcoded to UTF-8 on fetch, same as CCD.
  - PSS's raw file is ~400 columns wide, mostly sampling weights and survey items;
    `clean.py` keeps an explicit allowlist of directory/location columns.
  - PSS has no NCES-assigned `ST_SCHID` (unlike CCD/EDGE) — `clean.py` leaves it unset,
    so it comes through as NULL for private schools once joined, matching the old school
    crosswalk's convention of a blank state ID for private schools.
  - `SCHOOL_ID` (renamed from `PPIN`) and `SCHOOL_YEAR` match EDGE's/CCD's columns of
    the same name, since all three sources are meant to be joined.

## Combining sources

`orchestrate.py combine` (also run by `just all`) joins EDGE (the base — every school's
geocode, public and private) with CCD's public-school directory columns and PSS's
private-school directory columns, keyed on `SCHOOL_ID` + `SCHOOL_YEAR`, into a `schools`
view in `combined.duckdb`. It also builds `school_directory`, a curated/renamed subset of
`schools` for downstream consumption. Two columns collide by name across sources and are
dropped from the non-EDGE side rather than silently overwritten: `LEAID` (EDGE public
and CCD both carry it) and `CNTY` (EDGE private and PSS both carry it).

CCD and PSS each ship a `G_<grade>_OFFERED` boolean per grade level (`PK`, `KG`, `1`-`12`/
`13`, `UG`, `AE`, and for PSS `TKG`/`T1`). `clean.py` collapses these into two columns,
`LOW_GRADE`/`HIGH_GRADE` — the lowest and highest *K-12* grade a school offers — and drops
the per-grade flags entirely, since only PK/UG/etc. is otherwise ambiguous across sources.

## Consuming this repo

Add as a git submodule in a research project:

```bash
git submodule add <this-repo-url> data/<repo-name>
```
