---
phase: 01-contracts-and-ingest
plan: 03
status: complete
completed: 2026-12-10
requirements: [DATA-01, DATA-02, DATA-03]
key_files:
  created: [backend/src/adsb_trust/wire/{beast,sbs}.py, backend/src/adsb_trust/ingest/{hesperus_json,sbs,beast,cpr_pairing,common}.py, backend/scripts/make_beast_fixture.py, fixtures/captures/{sample.beast,sample.sbs,README.md}, fixtures/recordings/hesperus_testtxt/]
---

# 01-03 Summary: converters

- `adsbt convert hesperus-json|sbs|beast INPUT --out DIR` for all three formats; byte-identical on rerun (CLI test per format).
- test.txt: 1627 records → 1331 observations (1627 snapshot lines minus 726 stale repeats, plus 430 positions after 311 stale repeats), 204 aircraft, inferred gaps 2.1 s then 1.0 s ×6, `time.kind=inferred`, `synthetic_time=true`, `synthetic=false`. Times before the first snapshot are negative (aircraft last heard up to 290 s earlier).
- Beast: streaming reader with resync and full-body un-escaping (hypothesis round-trip over random splits), heartbeat/status/Mode A-C skipped and counted, 20·log10 signal conversion, 48-bit wrap, per-frame pyModeS decode, own CPR pairing (10 s window, no plausibility filter). Known pair decodes to 52.2658, 3.9389.
- SBS: 22-field parser, blanks stay unknown, explicit time zone (DST test), malformed and non-MSG lines counted.

Deviations: stale-repeat dedup also applies to snapshot lines (same `snapshot_t - seen` means no new message). Airspeed/heading from velocity subtypes 3-4 are not stored (no canonical field yet). Note: `app.js` falls back to `dlat`/`dlon` for position; the converter drops those non-standard fields, which only matters if someone feeds converted data to the old globe.
