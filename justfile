# Install Python deps and the Playwright browser CEEB collection needs
setup:
    pip install -r requirements.txt
    playwright install chromium

# Open a DuckDB UI w/ :memory:
duck:
    duckdb -ui

# Build the NCES data
build-nces:
    python -m collect.nces

# Build the CEEB data
build-ceeb:
    python -m collect.ceeb

# Build the school ID crosswalk
crosswalk:
    python -m crosswalk.build
