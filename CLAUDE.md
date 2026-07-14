# CLAUDE.md

## Project Overview

K-12 school ID crosswalk: connects CEEB codes, NCES EDGE IDs, and state
school IDs for K-12 schools, using only open, publicly available data. Ported
and narrowed from `school-id-crosswalk` -- higher-ed (IPEDS/NSC/CEEB college)
matching was dropped; only the K-12 side survived the port.

## Architecture

Two layers, not the simple single-source fetch/clean shape:

```
collect/ceeb.py, collect/nces.py, collect/census/*.py
    -> download/scrape each source, load into clean-data/<source>.duckdb

crosswalk/build.py
    -> attaches clean-data/{ceeb,nces,geography}.duckdb
    -> normalizes names via crosswalk/sql/*.sql
    -> iterative exact matching, then (optionally) fuzzy/duplicate matching
    -> writes crosswalk/school_crosswalk.csv
```

`utils/` holds shared helpers: `duckdb.py` (DuckDB wrapper), `conditionals.py`
(idempotent download/extract), `census.py` (TIGER shapefile base class),
`ceeb.py` (CEEB scrapers), `nces.py` (NCES EDGE downloader + scraper).

`raw-data/`, `extracted-zips/`, `clean-data/` are gitignored -- **no data is
committed to version control, by design**. Everything is reproducible via the
`just` recipes.

## Commands

```bash
just build-geography    # school districts, counties, states, ZCTAs
just build-nces          # NCES EDGE public/private school data
just build-ceeb           # College Board K-12 CEEB codes
just crosswalk             # match CEEB <-> NCES, write the crosswalk CSV
```

## Known open questions

`utils/ceeb.py`'s `CEEB_NCAA` (NCAA-site disambiguation for same-named
schools) is intentionally unused right now -- it works but is slow
(~47k-query multi-day scrape). Don't re-enable it without checking whether a
faster/better source has since been found.

## Formatting & Commits

Pre-commit hooks (`.pre-commit-config.yaml`) enforce `ruff-format`/`ruff --fix`
on every commit. Run `pre-commit install` once per clone if it wasn't run at
init.

Use the `gitmoji-commits` skill when writing commit messages for this project.

## Consumption

This repo is meant to be added as a git submodule by research projects:

```bash
git submodule add <url> data/<repo-name>
```

matching the `utoledo-project-init` skill's submodule flow (`just setup`, `just update-data`).
