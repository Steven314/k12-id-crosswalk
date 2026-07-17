# Crosswalk Information

## School Districts

These are identified by their LEA number (Local Education Agency).
The Census data uses this identifier.
The NCES data also has this identifier available for school-level data.

## Individual Schools

Individuals schools have multiple identifiers.
From the College Board they have CEEB codes (which I've called `ceeb`), and from NCES they have another identifier (which I've called `nces`).

This is the difficult part.
There is no 100% factual reference between these identification systems (that I could find).
Mark Davenport's is probably the best available resource, but I would like to do this only based on original government/organization data files.
Davenport links to a [PDF](https://brevard.edu/wp-content/uploads/2020/08/ceeb-lookup-masterlist.pdf) from 2020 which has CEEB codes with name, state, and ZIP code, but I don't know if that is reliable or very up-to-date.
(It is also 1,742 pages long :expressionless:)
Davenport also link to an NCAA webpage that can give the ZIP, state, city, street address, and name from a CEEB code.
Pulling all of those is a pain and takes a long time. (This approach has since been dropped in favor of pulling directly from College Board's own API -- see `collect/ceeb_utils/scraper.py`.)

### Issues

- There are a number of CEEB codes that correspond to schools of the same name
  in the same state. For example, there are four Lighthouse Christian Academies
  in California, two John Jay High Schools in New York, and two North High
  Schools in Ohio. That doesn't even consider slight variations, such as
  "Academy" versus "School".
  - Having a second data point associated with a CEEB code, such as ZIP codes
    from the NCAA site, would be useful.
- The NCAA site doesn't have every CEEB code that is found on the College Board
  site. That may not be much of an issue since the College Board has many codes
  for places other than high schools, which is mainly what I'm after.
- Pulling from the NCAA site takes a very long time. It takes a little under a
  second to run each query and there over 47,000 queries :neutral_face:.
  - This ended up being a multi-day process to slowly pull all the records and
    monitor it.
  - About 55% of College Board codes were found on the NCAA site.

### Matching Strategy

I chose an iterative strategy for matching the records.
Each step utilizes only the records which did not match in the previous step.

### Adjustments

#### General

- Some of the states had a slightly different representation between the NCAA
  data and the geometry data. These were unified to the geometry data form.
- Dots and dashes were removed.
- `and` was converted to `&`.
- `@` was converted to `at`.
- Leading or trailing `the` were removed.
- Special characters were removed or replaced with spaces.
- Some schools have a number associated with them. The number of signifier (`#`, `no`, `number`) was removed.
- `saint` was converted to `st`.
- Extra spaces were removed.
  - This includes squashing initials, for example, `j j a e p` to `jjaep`.
- Many schools, especially in the NCES data, abbreviated parts of the
  school name. These were expanded to say the full name where possible.
  - There were many such situations across the various types of schools.
  - Most of the adjustments are related to this.

#### Specific

Some of the changes above likely only altered a couple records, but their nature was still general.
