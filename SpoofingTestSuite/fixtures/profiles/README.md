# Field profiles

`hesperus_testtxt.profile.json` is made by `spoofsuite profile fixtures/recordings/hesperus_testtxt`.
It holds statistics measured from real traffic: integrity fields, categories, callsign shapes,
ICAO prefixes, signal strengths, and which fields appear on each kind of line. The simulator
and the spoof injector draw from it so that fake aircraft look like real ones.

**Source and credit:** the data is `test.txt` from Group 10's **Hesperus** project (UIUC;
Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT License,
copyright 2025 Derek Warner), copied to `fixtures/hesperus/` with its license. See `CREDITS.md`.

This is real traffic, but only about 9 seconds of it, with an unknown receiver location. That
means no RSSI-vs-range fit and no message rates. A test checks that this file matches what the
code measures from the fixture.
