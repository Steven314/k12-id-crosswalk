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
    ceeb.py              # College Board K-12 CEEB code scrape
    nces.py               # NCES EDGE public/private school geocode + search data
    census/
      school_districts.py # Census TIGER UNSD shapefiles
      counties.py          # Census TIGER county shapefiles
      states.py             # Census TIGER state shapefiles
      zip_codes.py          # Census TIGER ZCTA shapefiles
  crosswalk/
    build.py              # Crosswalk class: matches CEEB <-> NCES records
    sql/                   # SQL used to build/normalize/match tables
    README.md              # matching methodology notes
  utils/                  # shared DuckDB/download/scrape helpers
```

- `raw-data/`, `extracted-zips/`, `clean-data/` hold downloaded/intermediate
  artifacts and are gitignored -- **no data is committed to version control**,
  by design. Regenerate via the `just` recipes below.
- `clean-data/*.duckdb` holds one DuckDB file per source (`ceeb`, `nces`,
  `geography`); `crosswalk/build.py` attaches all of them and writes the final
  crosswalk to `crosswalk/school_crosswalk.csv`.

## Usage

```bash
just build-geography   # school districts, counties, states, ZCTAs
just build-nces         # NCES EDGE public/private school data
just build-ceeb          # College Board K-12 CEEB codes
just crosswalk            # match CEEB <-> NCES and write the crosswalk CSV
```

## Sources

- [CEEB](https://satsuite.collegeboard.org/k12-educators/tools-resources/k12-school-code-search) -- College Board K-12 school code search (scraped)
- [NCES EDGE](https://nces.ed.gov/programs/edge/Geographic/SchoolLocations) -- public/private school geocode data; also carries `state_school_id`
- [US Census Bureau TIGER/Line](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html) -- school district, county, state, ZCTA geometries

At the K-12 level, individual schools are connected to their district (via
LEA/NCES district code) in addition to ZIP, county, and state.

### Known open questions

- **NCAA enrichment** (`utils/ceeb.py`'s `CEEB_NCAA`) is currently unused. It
  disambiguates same-named schools by attaching address/city/state/ZIP from
  the NCAA eligibility site to a CEEB code, but the scrape is slow (a
  multi-day, ~47,000-query process). A faster or more reliable
  disambiguation source may exist -- worth researching before re-enabling,
  replacing, or dropping it for good.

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
