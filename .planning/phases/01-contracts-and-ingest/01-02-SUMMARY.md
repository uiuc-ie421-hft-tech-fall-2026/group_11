---
phase: 01-contracts-and-ingest
plan: 02
status: complete
completed: 2026-12-10
requirements: [DATA-01, DATA-02, DATA-03]
key_files:
  created: [backend/src/adsb_trust/schema/{capability,observation,manifest,export}.py, backend/src/adsb_trust/recording/{jsonl,writer}.py, docs/schema/*.v1.json, docs/recording-format.md]
---

# 01-02 Summary: canonical format and manifest

- `Observation` (frozen slotted dataclass, schema v1) with unit-named optional fields; unknowns omitted from JSON. `validate()` checks ICAO form, ranges, lat/lon pairing, finiteness.
- `Capability` enum shared by manifests and detectors.
- `RecordingManifest` (pydantic, extra=forbid): `TimeInfo` enforces `synthetic_time` == (kind in inferred/synthetic); `ReceiverInfo` enforces unknown ⇒ empty and configured/estimated ⇒ lat/lon.
- Writer: sorted-key compact JSONL, gzip with mtime=0, sha256 and counts in the manifest, no wall-clock values. Byte-identity proven by tests for plain and gzip.
- JSON Schemas generated from the code (`adsbt schema export`); drift test and CI step.

Deviation: manifest `counts` gained `t_backwards` and `skipped` (by reason) so converters report what they dropped.
