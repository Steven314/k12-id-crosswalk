from utils.ceeb import CEEB_NCAA, CEEBHighSchool
from utils.duckdb import DuckDB

# The K-12 school CEEB codes are six digits. There is no publicly available
# nationwide index of these -- see utils/ceeb.py for the scrape approach.
#
# An NCAA website has a way that given a CEEB code you can get the name,
# address, city, state, and ZIP code. That path (ncaa_hs) is currently
# disabled -- see utils/ceeb.py's CEEB_NCAA docstring.

if __name__ == "__main__":
    high_school: bool = True
    ncaa_hs: bool = False

    # for ncaa_hs:
    overwrite_duckdb: bool = False

    if high_school:
        with DuckDB("clean-data/ceeb.duckdb") as duck:
            with CEEBHighSchool(duck, timeout_limit=60) as ceeb:
                ceeb.process()
                ceeb.collect_data()
                ceeb.append_to_duckdb()

    if ncaa_hs:
        # This needs the above high school section done.
        with DuckDB("clean-data/ceeb.duckdb") as duck:
            ceeb_codes = (
                duck.sql("select distinct ceeb_code from school order by ceeb_code ")
                .pl()["ceeb_code"]
                .to_list()
            )

        chunk_length = 50
        ceeb_codes_split = [
            ceeb_codes[i : i + chunk_length]
            for i in range(0, len(ceeb_codes), chunk_length)
        ]

        print(
            f"This will gather {len(ceeb_codes)} CEEB codes"
            + f" in {len(ceeb_codes_split)} chunks of {chunk_length} each."
        )

        for i, ceeb_code_segment in enumerate(ceeb_codes_split):
            print(i)

            ceeb = CEEB_NCAA()
            ceeb.iterate(ceeb_code_segment)
            ceeb.combine_data()
            ceeb.write_ndjson()

            if overwrite_duckdb:
                with DuckDB("clean-data/ceeb.duckdb") as duck:
                    ceeb.append_to_duckdb(duck, quiet=True)
