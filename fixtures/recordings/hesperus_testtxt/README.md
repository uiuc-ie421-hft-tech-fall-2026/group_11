# hesperus_testtxt

Canonical recording converted from `group_10_project-main/cesium_app/src/test.txt`.

**Credit:** the data was recorded by **Group 10's "Hesperus" project** (UIUC, Spring 2025;
Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT license,
(c) 2025 Derek Warner) with their Raspberry Pi receiver and dump1090-fa. See `CREDITS.md`.

It is about 9 seconds of real traffic near Chicago O'Hare (204 aircraft). It has no
timestamps, so times are inferred (`manifest.json`: `time.kind = inferred`,
`synthetic_time = true`). Good for plumbing tests, not for judging detectors.

Regenerate from `backend/`:

```bash
uv run adsbt convert hesperus-json ../group_10_project-main/cesium_app/src/test.txt \
  --out ../fixtures/recordings/hesperus_testtxt
```
