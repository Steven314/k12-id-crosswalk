# CLAUDE.md

## Project Overview

K-12 school ID crosswalk: connects CEEB codes, NCES EDGE IDs, and state
school IDs for K-12 schools, using only open, publicly available data. Ported
and narrowed from `school-id-crosswalk` -- higher-ed (IPEDS/NSC/CEEB college)
matching was dropped; only the K-12 side survived the port.

## Architecture

Two layers, not the simple single-source fetch/clean shape:

```
collect/ceeb.py -> collect/ceeb_utils/
    -> scrapes College Board's CEEB code search (Playwright grabs an API key,
       then the codes come from the API directly), loads into
       collect/ceeb_utils/ceeb.duckdb (own raw/ dir, gitignored)

collect/nces_edge/ (git submodule, run by `just build-nces`)
    -> nces-edge pipeline (own README): fetches/cleans EDGE, CCD, PSS
       and combines them into a `school_directory` view in
       collect/nces_edge/combined.duckdb (own raw/clean/api-cache dirs, also
       gitignored)

crosswalk/build.py
    -> attaches collect/ceeb_utils/ceeb.duckdb and
       collect/nces_edge/combined.duckdb (aliased as `nces`)
    -> normalizes names via crosswalk/sql/*.sql
    -> iterative exact matching, then (optionally) fuzzy/duplicate matching
    -> writes crosswalk/school_crosswalk.csv
```

Each source manages its own raw/intermediate artifacts and DuckDB file under
its own `collect/` subpackage rather than a shared `raw-data/`/`clean-data/`
dir. All are gitignored -- **no data is committed to version control, by
design**. Everything is reproducible via the `just` recipes.

`utils/` holds `duckdb.py`, the DuckDB wrapper shared by `collect/ceeb.py`,
`collect/ceeb_utils/`, and `crosswalk/build.py`.

## Commands

Python env is managed by [`uv`](https://docs.astral.sh/uv/); `just` recipes run through
`uv run`, which syncs the environment from `pyproject.toml`/`uv.lock` automatically -- no
separate install step. Add new dependencies with `uv add <package>` (not by hand-editing
`pyproject.toml` + `uv lock`).

```bash
just setup       # install Playwright's chromium (needed by build-ceeb)
just build-nces   # NCES EDGE/CCD/PSS public + private school data
just build-ceeb    # College Board K-12 CEEB codes
just crosswalk       # match CEEB <-> NCES, write the crosswalk CSV
```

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
