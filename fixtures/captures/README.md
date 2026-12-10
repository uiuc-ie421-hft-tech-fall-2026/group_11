# Fixture captures

Small hand-made inputs for converter tests. **They are not real traffic**; convert them
with `--synthetic` so their manifests say so.

| File | Format | What it contains |
|------|--------|------------------|
| `sample.beast` | Raw Beast bytes (dump1090 port 30005) | Textbook ADS-B frames from J. Sun, *The 1090 Megahertz Riddle* (https://mode-s.org/decode/) and the pyModeS documentation (ident KLM1023, an even/odd position pair decoding to 52.2658 N, 3.9389 E, two velocity messages) laid out over ~31 s of a 12 MHz counter. It includes every parsing trap: leading garbage, a signal byte and MLAT counters containing `0x1A` (escaped), a heartbeat, a receiver status frame and a frame with a broken CRC. Rebuild with `uv run python scripts/make_beast_fixture.py` from `backend/`. |
| `sample.sbs` | SBS/BaseStation text (dump1090 port 30003) | 3 aircraft near O'Hare over ~20 s, local time 2026-12-01 14:30 (America/Chicago), message types 1, 3, 4, 5, 6 and 8, one line with all-blank fields, one truncated line, one non-MSG line, and a mix of CRLF and LF line endings. |

The real sample data is `group_10_project-main/cesium_app/src/test.txt`, recorded by
**Group 10's Hesperus project** (UIUC, Spring 2025; Derek Warner, Vani Ramesh, Sirihaasa
Nallamothu, Swetha Yegappan; MIT license). Its converted form is in
`fixtures/recordings/hesperus_testtxt/`. See `CREDITS.md`.
