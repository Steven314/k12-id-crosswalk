# K-12 School ID Crosswalk

Connects K-12 school identification systems (CEEB codes, NCES EDGE IDs, state
school IDs) with minimal manual intervention, using only open-source, publicly
available data. Intended for use as a git submodule in downstream research
projects.

This is a narrowed, from-scratch port of `school-id-crosswalk`, which also
covered higher-ed (IPEDS/NSC/CEEB college) crosswalks. Only the K-12 side is
carried forward here; see that repo if higher-ed matching is ever needed
again.

## Structure

This pipeline doesn't fit the simple single-source download-and-clean shape:
it has a **collection layer** (multiple independent sources) and a
**crosswalk layer** (SQL + iterative/fuzzy matching in DuckDB that joins them
together).

```
k12-id-crosswalk/
  collect/
    ceeb.py               # thin entrypoint into collect/ceeb_utils/
    ceeb_utils/             # College Board K-12 CEEB code scraper (Playwright grabs
                             #   an API key, then the actual codes come from the API)
    nces.py                # thin entrypoint into collect/nces_edge/
    nces_edge/              # vendored nces-edge pipeline (own README) -- fetches,
                             #   cleans, and combines EDGE/CCD/PSS into a single
                             #   `school_directory` view in combined.duckdb
  crosswalk/
    build.py               # Crosswalk class: matches CEEB <-> NCES records
    sql/                    # SQL used to build/normalize/match tables
    README.md               # matching methodology notes
  utils/                   # duckdb.py, the DuckDB wrapper shared by collect/ceeb.py,
                            #   collect/ceeb_utils/, and crosswalk/build.py
```

- Each source manages its own raw/intermediate artifacts and DuckDB file
  under its own `collect/` subpackage, gitignored -- **no data is committed
  to version control**, by design. Regenerate via the `just` recipes below.
  `collect/ceeb_utils/` writes `raw/` and `ceeb.duckdb`; `collect/nces_edge/`
  (own README) writes `raw/`, `clean/`, `_api_cache/` per source, and
  `combined.duckdb`. `crosswalk/build.py` attaches both (NCES under an explicit
  `nces` alias) and writes the final crosswalk to
  `crosswalk/school_crosswalk.csv`.

## Usage

Requires [`uv`](https://docs.astral.sh/uv/) on PATH. The Python environment syncs
automatically from `pyproject.toml`/`uv.lock` on first `just` recipe -- no separate
install step.

```bash
just setup       # install Playwright's chromium (needed by build-ceeb to grab an API key)
just build-nces   # NCES EDGE/CCD/PSS public + private school data
just build-ceeb    # College Board K-12 CEEB codes
just crosswalk       # match CEEB <-> NCES and write the crosswalk CSV
```

## Sources

- [CEEB](https://satsuite.collegeboard.org/k12-educators/tools-resources/k12-school-code-search) -- College Board K-12 school code search (scraped)
- [NCES EDGE](https://nces.ed.gov/programs/edge/Geographic/SchoolLocations) -- public/private school geocode data; also carries `state_school_id`

At the K-12 level, individual schools are connected to their district via
LEA/NCES district code.

### Known open questions

- **The crosswalk is not guaranteed 1:1 on NCES ID.** ~136 NCES IDs are
  matched to more than one CEEB code (max observed: 3). This is a real
  characteristic of the source data, not a matching bug: NCES's Private
  School Universe Survey sometimes issues one ID per institution/network
  while College Board issues a separate CEEB code per testing
  site/program/campus. Consumers doing a naive `join ... using (nces)` and
  expecting one row per NCES ID should dedupe or aggregate first.

## Tools & Software

- [DuckDB](https://duckdb.org)
  - [Spatial Extension](https://duckdb.org/docs/stable/core_extensions/spatial/overview) for handling shapefiles from the US Census Bureau.
  - [Excel Extension](https://duckdb.org/docs/stable/core_extensions/excel) for loading `.xlsx` data files.
- Python
- [Just](https://github.com/casey/just) for automation and ensuring the results are up-to-date with the code.

## Related Projects

- [`UCBoulder/ceeb_nces_crosswalk`](https://github.com/UCBoulder/ceeb_nces_crosswalk)
- [NORC at University of Chicago, Appendix B (pdf)](https://www.norc.org/content/dam/norc-org/pdfs/HAA%20Phase%201%20Main%20Findings%20Report%20-%20NORC%20-%208.31.2011.pdf)
- Mark Davenport's [presentation](https://uncg.sharepoint.com/:b:/s/dept-10803/EYNEBgCkV2NNovX2c5mVxqwBD0xGGy57gvIvZsqgC6ZKyQ?e=crofWT) from the [NCAIR 2025 Conference](https://nc-air.org/2025-ncair-conference-presentations/).
  - His presentation has some useful information about how the NCES and LEA codes are constructed.

If I find more, I will add them here.

## Consuming this repo

Add as a git submodule in a research project:

```bash
git submodule add <this-repo-url> data/<repo-name>
```
