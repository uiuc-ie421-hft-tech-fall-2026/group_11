# Hesperus sample data (Group 10)

`test.txt` is the sample ADS-B data from **Group 10's "Hesperus" project** (UIUC, Spring 2025;
Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan). It is about 9 seconds of
dump1090-fa aircraft.json records (1627 records, Chicago O'Hare area) recorded with their
Raspberry Pi receiver. It was `cesium_app/src/test.txt` in their project and is copied here
unchanged.

License: MIT, Copyright (c) 2025 Derek Warner. The license text is in [`LICENSE`](LICENSE),
copied from their project as the MIT license requires.

The rest of their project (Julia backend, Cesium globe, Raspberry Pi code) was removed from
this repository on 2026-12-11 at Matthew's request, because Group 5's globe is the target. It
is still in the git history: `git show 190e4bc:group_10_project-main/README.md`. See
[`CREDITS.md`](../../CREDITS.md).

Used by: the `hesperus-json` converter and its tests (`backend/`), the converted recording in
`fixtures/recordings/hesperus_testtxt/`, and the parked spoofing suite's field profile.
