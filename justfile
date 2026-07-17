# Install Python deps and the Playwright browser CEEB collection needs
setup:
    pip install -r requirements.txt
    playwright install chromium

# Open a DuckDB UI w/ :memory:
duck:
    duckdb -ui

# Build all of the geography
build-geography: build-school-districts build-counties build-states build-zctas

# Build the school districts geography
build-school-districts:
    python -m collect.census.school_districts

# Build the county geography
build-counties:
    python -m collect.census.counties

# Build the state geography
build-states:
    python -m collect.census.states

# Build the ZCTA geography
build-zctas:
    python -m collect.census.zip_codes

# Build the NCES data
build-nces:
    python -m collect.nces

# Build the CEEB data
build-ceeb:
    python -m collect.ceeb

# Build the school ID crosswalk
crosswalk:
    python -m crosswalk.build
