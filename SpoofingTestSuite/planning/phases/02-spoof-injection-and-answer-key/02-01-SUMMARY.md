---
phase: 02-spoof-injection-and-answer-key
plan: 01
status: complete
completed: 2026-12-10
key_files:
  created: [backend/src/adsb_trust/{geo,rng,sources,schema_files}.py, backend/src/adsb_trust/sources.toml, backend/src/adsb_trust/labels/{models,io}.py, backend/src/adsb_trust/injector/specs.py, docs/schema/{labels,truth,scenario}.v1.json]
---

# 02-01 Summary: answer-key contracts, specs, citations

- `LabelRow` / `AttackTruth` / `BenignEvent` / `Truth` / `ScenarioManifest` (pydantic) with `check_consistency`; `write_answer_key` / `read_answer_key` write `truth/labels.jsonl` and `truth/truth.json` deterministically.
- Attack specs (`ghost`, `path_shift`, `replay`, `dup_icao`, `drift`) with tiers T0-T3, `RfModel` (`fixed`, `attacker_site`, `distance_consistent`; T3 iff distance_consistent) and a required `[cite]` block; `attack_id = {type}-{sha8}` of the canonical spec.
- Citation registry `sources.toml` (S1-S22, S19b) checked by `sources.check_keys`; `test_citations` checks every module's `Sources:` section and that registry keys appear in 02-RESEARCH.md.
- `SourceInfo.format` gains `"sim"`; import-linter contracts keep detectors away from labels, injector, sim and suites.
