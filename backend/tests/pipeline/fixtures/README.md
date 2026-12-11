# Pipeline test fixtures

`aircraft-mini.csv.gz`: 42 rows of the tar1090-db aircraft database (csv branch, commit
33dd01d, 2026-12-07; https://github.com/wiedehopf/tar1090-db/tree/csv), built by wiedehopf from
the Mictronics aircraft database (https://www.mictronics.de/aircraft-database/). Rows
`40621D` (G-STBC, B77W) and `4840D6` (PH-KZD, F70) match the textbook frames in synthetic IQ;
the other 40 are the file's first rows, there only because readsb ignores a database smaller
than 1000 bytes (`aircraft.c`, readsb 5a43f40). See CREDITS.md.
