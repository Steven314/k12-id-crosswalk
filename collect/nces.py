from collect.nces_edge import orchestrate

# NCES publishes school-level directory and geocode data across three
# sources: EDGE (geocodes/coordinates), CCD (public school directory), and
# PSS (private school directory). `collect/nces_edge/` is vendored from the
# `nces-edge` pipeline, which fetches, cleans, and combines all three into a
# single `school_directory` view in `collect/nces_edge/combined.duckdb` --
# crosswalk/build.py attaches that file directly.

if __name__ == "__main__":
    orchestrate.main()
