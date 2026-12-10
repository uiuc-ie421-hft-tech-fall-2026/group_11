---
phase: 02-spoof-injection-and-answer-key
plan: 04
status: complete
completed: 2026-12-10
key_files:
  created: [backend/src/adsb_trust/injector/attacks/{replay,dup_icao}.py, backend/tests/injector/test_rf_independence.py, docs/attacks.md]
---

# 02-04 Summary: replay, duplicate ICAO, RF model

- Replay (same or new ICAO) and duplicate ICAO (clone labeled `stream: "spoof"`, needs per-message data; skipped with a reason on snapshot data).
- `attacker_site` changed to one level per fake aircraft drawn from the real RSSI distribution plus noise (no fixed site), so the RSSI marginal matches real data; tests check within-aircraft RSSI-distance correlation is ~0 for injected and negative for benign, and T3 follows the fitted law.
