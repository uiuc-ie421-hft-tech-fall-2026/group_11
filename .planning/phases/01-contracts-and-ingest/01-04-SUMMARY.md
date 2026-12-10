---
phase: 01-contracts-and-ingest
plan: 04
status: complete
completed: 2026-12-10
requirements: [PLUG-01, PLUG-02]
key_files:
  created: [backend/src/adsb_trust/schema/verdict.py, backend/src/adsb_trust/plugin_api/{detector,context,track,validate,mock}.py, backend/examples/minimal_detector.py, docs/plugin-contract.md, docs/protocol/ws-v1.md, docs/schema/verdict.v1.json, fixtures/verdicts/hesperus_testtxt.mock.verdicts.jsonl]
---

# 01-04 Summary: plugin and verdict contract

- `API_VERSION = "1.0.0"`. `Detector` Protocol (runtime-checkable): `meta`, `reset(ctx)`, `update(obs, track) -> Verdict | None`. `DetectorMeta`, `RunContext` (receiver, capabilities, seeded RNG, params; no clock, no labels), `TrackView` + `IcaoTrackView`.
- `Verdict`/`Reason` (score = trust, 1 trusted). `validate_verdict`/`validate_meta` reject out-of-range or NaN scores, score with non-ok status, undeclared or badly named codes, bad severity, non-scalar evidence, major-version mismatch.
- mypy --strict accepts `examples/minimal_detector.py` and a good case; rejects a bad case (tests run mypy as a subprocess, marked slow, run in CI).
- `MockDetector` + `adsbt mock-verdicts`: deterministic, seed-sensitive; committed stream for test.txt (1331 verdicts, all four statuses, all three codes) validates against `verdict.v1.json`.
- `docs/protocol/ws-v1.md`: additive envelope (`track_id`, `t`, `verdicts` map, alerts/session sketches) compatible with the current `ws.js`/`app.js`.

Phase status: 119 tests, 98.6% line coverage locally (gate 90%).
