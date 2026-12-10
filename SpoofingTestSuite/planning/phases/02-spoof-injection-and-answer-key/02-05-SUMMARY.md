---
phase: 02-spoof-injection-and-answer-key
plan: 05
status: complete
completed: 2026-12-10
key_files:
  created: [backend/src/adsb_trust/scenarios/{suite,build,leakage}.py, configs/suites/{ci-mini,core-v1}.toml, docs/{suites,answer-key}.md]
---

# 02-05 Summary: suites and leakage probe

- `adsbt suite build|list`: bases (recording or synth+seed) and groups (attack/clean/hard_negative, tiers, sweeps, seeds); split rules enforced; test split uses `[test_rf]`; input-hash cache; `suite.json` with hashes and a `skipped` list.
- `ci-mini` (32 scenarios, 10-min traffic) is built in CI; `core-v1` (239 scenarios) is the main suite (not built in CI).
- `adsbt leakage-probe`: chunks of 20 messages per (scenario, ICAO, kind, injected), artifact features, HistGradientBoosting with GroupKFold by scenario, mean of 3 runs. ci-mini: ghost 0.55, path_shift 0.53, drift 0.53, dup_icao 0.59, replay 0.39 (gate <= 0.60); positive control 1.00 (>= 0.90).
- Leaks the probe found and that were fixed: per-message presence flicker on injected aircraft, identity fields dropped twice, drift speeds written with an extra decimal.
- Open: full-text check of S4/S5 (arXiv and Mendeley blocked from the build environment).
