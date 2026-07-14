from utils.duckdb import DuckDB
from utils.nces import NCES, NeoNCES

# The Department of Education publishes a shapefile and data for each public
# and private K-12 school each year. This is published on an antiquated
# webpage that was kind of hard to find.
#
# (NCES/NeoNCES also support "postsecondary" -- deliberately not pulled here
# since this pipeline is K-12 only.)

if __name__ == "__main__":
    year = 2023

    school_types = ["public", "private"]

    schools = [NCES(year, school) for school in school_types]

    with DuckDB("clean-data/nces.duckdb") as duck:
        duck.install_and_load_extension("excel", use_https=True)

        for school in schools:
            school.download()
            school.extract()
            school.append_to_duckdb(duck)

    with DuckDB("clean-data/nces.duckdb") as duck:
        with NeoNCES(duck) as nces:
            nces.iterate("public")
            nces.iterate("private")

            nces.gather()
            nces.append_to_duckdb()
