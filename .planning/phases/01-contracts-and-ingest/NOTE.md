# Note (2026-12-10)

Phase 1 is complete and its plan files are kept as written. When the project refocused on the
IQ → decoder → globe → database pipeline, the parts of this phase that only serve spoofing
detection moved to `SpoofingTestSuite/`:

- plan 01-04's detector plugin and verdict contract (`plugin_api/`, `verdict.py`), the mock
  verdict stream and `docs/plugin-contract.md`, `docs/protocol/ws-v1.md`;
- the example detector (`backend/examples/minimal_detector.py`).

Everything else (canonical observation, manifest, JSONL I/O, Beast/SBS/aircraft.json converters,
JSON Schemas for observation and manifest) stays in `backend/` and is the base for the database
loader (Phase 5). Paths such as `backend/src/adsb_trust/plugin_api/` in these files now live under
`SpoofingTestSuite/backend/src/spoof_suite/`.
