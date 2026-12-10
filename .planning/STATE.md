---
gsd_state_version: '1.0'
status: planning
progress:
  total_phases: 6
  completed_phases: 1
  total_plans: 4
  completed_plans: 4
  percent: 17
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-10)

**Core value:** Any published spoofing-detection method can be plugged in and objectively, repeatably scored against tracked spoof injections, so the team can pick the best one on evidence and show it working live on the globe.
**Current focus:** Phase 1 - Contracts and Ingest

## Current Position

Phase: 1 of 6 (Contracts and Ingest) complete; next Phase 2 (Spoof Injection) or Phase 5 (live track, can start now)
Plan: 4 of 4 in Phase 1
Status: Phase 1 implemented, in PR review
Last activity: 2026-12-10 — Phase 1 implemented (119 tests, ~99% coverage). Before that: Phase 1 planned (4 plans, waves 1-4; step 1 renames the legacy folder to group_10_project-main/). Earlier: plan reframed as a test suite (ingest → inject + track → run plugin → score); published method library and selection added (51/51 v1 requirements mapped), awaiting user review

Progress: [██░░░░░░░░] 17%

## Performance Metrics

**Velocity:**
- Total plans completed: 4
- Average duration: - min
- Total execution time: 0.0 hours

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| - | - | - | - |

**Recent Trend:**
- Last 5 plans: -
- Trend: -

*Updated after each plan completion*

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table.
Recent decisions affecting current work:

- [Reframe]: The product is a four-stage test suite; detectors are published methods saved as cited plugin configs; the comparison's winner (by a written rule) drives the live globe via `live.toml`. Live pipeline, globe, and replay phases are kept unchanged in scope.
- [Roadmap]: Two tracks after Phase 1. Test-suite track 1 → 2 → 3 → 4 is the critical path; live track (Phase 5) can start after Phase 1 with mock verdicts; Phase 6 joins them.
- [Roadmap]: Research's 8 phases folded to 6. Raw frame path and CPR (research phase 7) are v2 (RAW-01, RAW-02); real-feed hookup (research phase 8) is LIVE-04 inside Phase 5.
- [Phase 1]: Verdict score is trust (1.0 trusted, 0.0 spoofed); Detector Protocol is meta + reset(ctx) + update(obs, track) -> Verdict | None, API 1.0.0. test.txt converts with inferred time (snapshot gaps from `seen` deltas: 2.1 s then 1.0 s). See phases/01-contracts-and-ingest/01-CONTEXT.md.
- [Phase 1]: The Hesperus folder was renamed from legacy to `group_10_project-main/` (Matthew, 2026-12-10).
- [Phase 5 plan]: Globe copied into `web/` with Group 10 Hesperus credited (Matthew, 2026-12-10). Phase 5 plans 05-01..05 build on Phase 1 contracts with mock detectors; 05-06 waits for Phases 3-4. Phase 3 and 5 share `tracking/` and the EVAL-08 alert policy: whichever executes first builds them.
- [Roadmap]: Plugin contract (PLUG-01, PLUG-02) freezes in Phase 1; plugin host behavior (PLUG-03..05) lands in Phase 3; authoring guide and testkit (PLUG-06) wait for Phase 4 so they describe real detectors.

### Pending Todos

- Ask the professor for: protocol (Beast 30005 or SBS 30003), host, port, TCP vs UDP, verbatim vs cooked mode, receiver lat/lon and gain, and a 10-30 min raw Beast capture.
- Ask the professor specifically whether one of his multi-day Beast captures can be shared; it unlocks RAW-01/RAW-02 (CPR method) as an inserted phase.
- Draft the winner-selection rule (SEL-02) with the team before the Phase 4 comparison run.
- Confirm with the user before moving `group_10_project-main/cesium_app` to `web/`.

### Blockers/Concerns

- `test.txt` is weak data: about 10 s of decoded snapshots, no timestamps, 93 aircraft with positions, no duplicates. It supports plumbing tests only, and Phase 1 must flag it synthetic-time.
- No raw Beast recording exists, so CPR, timing realism, and Kalman tuning are blocked on a capture. Synthetic baselines must be flagged as such.
- RSSI efficacy is unknown. Check that RSSI correlates with range on real data before investing in the Phase 4 RSSI detector.
- Plugin audience is unknown, which sets how much to invest in the authoring guide (PLUG-06).
- Method citations in REQUIREMENTS.md come from search-level research; each paper must be read in full before its plugin is frozen.
- Metric definitions (grace window, duplicate-ICAO credit, false-positive denominator) need sign-off before Phase 3 freezes the evaluator.
- Latent `coneEntity` bug in legacy `app.js` should not be copied into the globe work.

## Deferred Items

Items acknowledged and carried forward from previous milestone close:

| Category | Item | Status | Deferred At |
|----------|------|--------|-------------|
| v2 scope | RAW-01, RAW-02 (raw Mode S frames, CPR detector) | Deferred; pull in if raw Beast capture arrives early | Roadmap 2026-12-10 |
| v2 scope | EVX-01..03, VZX-01 (sweeps, ablation, ML baseline, trust timeline) | Deferred | Roadmap 2026-12-10 |

## Session Continuity

Last session: 2026-12-10
Stopped at: Phase 1 implemented; waiting for Matthew's review of PR #2
Resume file: None (next: plan Phase 2)
