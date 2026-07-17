from utils.ceeb import CEEBHighSchool
from utils.duckdb import DuckDB

# The K-12 school CEEB codes are six digits. There is no publicly available
# nationwide index of these -- see utils/ceeb.py for how they're fetched.

if __name__ == "__main__":
    with DuckDB("clean-data/ceeb.duckdb") as duck:
        with CEEBHighSchool(duck, timeout_limit=60) as ceeb:
            ceeb.process()
            ceeb.collect_data()
            ceeb.append_to_duckdb()
