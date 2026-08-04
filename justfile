# Install the Playwright browser CEEB collection needs (Python deps sync automatically via `uv run`)
setup:
    uv run playwright install chromium

# Open a DuckDB UI w/ :memory:
duck:
    duckdb -ui

# Build the NCES data
build-nces:
    uv run python -m collect.nces

# Build the CEEB data
build-ceeb:
    uv run python -m collect.ceeb

# Build the school ID crosswalk
crosswalk:
    uv run python -m crosswalk.build
