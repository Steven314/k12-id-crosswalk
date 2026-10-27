SELECT
    strength: '0) college board direct nces id',
    ceeb,
    -- College Board pads 8-character PSS private school IDs with '0000';
    -- public NCES IDs start with a state FIPS code and never do.
    nces: if(nces LIKE '0000%', substr(nces, 5), nces)
FROM ceeb.school
WHERE nces IS NOT NULL
