# Check out the nces-edge submodule and install the Playwright browser CEEB collection needs (Python deps sync automatically via `uv run`)
setup:
    git submodule update --init
    uv run playwright install chromium

# Open a DuckDB UI w/ :memory:
duck:
    duckdb -ui

# Build the NCES data
build-nces:
    cd collect/nces_edge && uv run --project ../.. python orchestrate.py all

# Build the CEEB data
build-ceeb:
    uv run python -m collect.ceeb

# Build the school ID crosswalk
crosswalk:
    uv run python -m crosswalk.build
