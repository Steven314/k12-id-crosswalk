import os

from collect.ceeb_utils.scraper import CEEBHighSchool
from utils.duckdb import DuckDB

# The K-12 school CEEB codes are six digits. There is no publicly available
# nationwide index of these -- see collect/ceeb_utils/scraper.py for how
# they're fetched.

CEEB_DB_PATH = os.path.join("collect", "ceeb_utils", "ceeb.duckdb")

if __name__ == "__main__":
    with DuckDB(CEEB_DB_PATH) as duck:
        with CEEBHighSchool(duck, timeout_limit=60) as ceeb:
            ceeb.process()
            ceeb.collect_data()
            ceeb.append_to_duckdb()
