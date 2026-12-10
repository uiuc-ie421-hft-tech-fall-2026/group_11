# Roadmap: group-11-spoofing-visualization

## Overview

This roadmap builds the ADS-B spoofing-detector test bench from the measurement core outward. Phase 1 freezes the contracts (canonical observation, plugin Protocol, verdict schema) and converts the existing recording into the canonical format. Phases 2-4 are the measurement track: labeled spoof scenarios, then a deterministic runner and fair evaluator checked by baseline detectors, then the reference detectors that prove the framework end to end. Phase 5 is the live track: a fake dump1090 feed, a relay, and the existing Cesium globe colored by whichever detector the user selects, with alerts and reasons. It needs only the Phase 1 contracts to start, so it can run alongside Phases 2-4 using mock verdicts. Phase 6 joins the two tracks so a stored run replays on the globe with a ground-truth overlay and matches the batch report. Raw-frame injection and CPR detection are v2 and are not in this roadmap.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [ ] **Phase 1: Contracts and Canonical Data** - Canonical recording format, manifests, and the versioned plugin and verdict contracts everything else builds on
- [ ] **Phase 2: Scenario Generator and Labeled Suites** - Seeded, byte-reproducible spoof scenarios with ground-truth labels, grouped into dev/test suites
- [ ] **Phase 3: Plugin Host, Runner, and Evaluation** - Deterministic CLI runner, isolated plugin host, fair shared alert policy, and the full metrics report verified by baselines
- [ ] **Phase 4: Reference Detectors and Authoring Guide** - Kalman, duplicate-ICAO, NIC/NACp, RSSI, and ensemble plugins evaluated through the harness, plus the guide and testkit for new detectors
- [ ] **Phase 5: Live Pipeline and Globe** - Fake dump1090 feed to relay to Cesium globe, colored by a selected detector's trust, with alerts and per-aircraft reasons
- [ ] **Phase 6: Replay and Run Viewer** - Replay stored runs on the globe with play/pause/seek and a ground-truth overlay that matches the batch report

## Execution Notes

**Two tracks, one join.**
- Measurement track: 1 → 2 → 3 → 4 (critical path).
- Live track: 1 → 5. After Phase 1 freezes the contracts, Phase 5 can start in parallel with Phases 2-4 using mock verdicts that validate against the verdict schema. Its last plan (wiring real detectors through the plugin host) waits for Phase 3.
- Join: Phase 6 needs run directories from Phase 3 and the globe from Phase 5, and is most meaningful once Phase 4's detectors exist.
- Within the measurement track, the plugin host and runner core in Phase 3 only need Phase 1 and may start alongside Phase 2, using a small handmade labeled fixture until the real suites land.

**Phase 1 skeleton work not tied to a requirement** (from research): uv project, CI import rules that keep detectors blind to recordings and labels, WebSocket verdict-envelope doc, and moving `legacy/cesium_app` to `web/` after a legacy baseline commit. The `web/` move needs user confirmation before it happens.

**Research flags for plan-phase:**
- Phase 2: attacker model and tiers, grace window for detection credit, duplicate-ICAO credit rules, false-positive denominator (aircraft-hours).
- Phase 3: sign-off on the metric definitions above before the evaluator is frozen.
- Phase 4: duplicate-ICAO track splitting, RSSI baseline fit (first check that RSSI correlates with range on real data), Kalman maneuver handling.
- Phase 5: run a 1000-aircraft Cesium load test early. Do not copy the latent `coneEntity` bug in legacy `app.js`.

**Deferred to v2** (not in any phase): RAW-01, RAW-02 (raw Mode S frames and CPR detector; pull into v1 as an inserted phase if a raw Beast capture arrives early), EVX-01..03, VZX-01.

## Phase Details

### Phase 1: Contracts and Canonical Data
**Goal**: Developers have one canonical recording format and frozen, versioned plugin and verdict contracts, so the measurement track and the live track can be built independently against them.
**Depends on**: Nothing (first phase)
**Requirements**: DATA-01, DATA-02, DATA-03, PLUG-01, PLUG-02
**Success Criteria** (what must be TRUE):
  1. Developer can run a convert command on legacy `test.txt` and on Beast and SBS captures (fixture captures until a real one exists) and get canonical per-message JSONL with event timestamps.
  2. Every converted recording has a manifest recording source, sha256, receiver location if known, synthetic flag, and counts, and the `test.txt` conversion is flagged synthetic-time because the source has no timestamps.
  3. Developer can write a minimal detector as a Python class implementing the versioned plugin Protocol (name, required capabilities, update on observation, reset) and the type checker accepts it.
  4. A detector's return value (score 0..1, status of ok/warming/not applicable/error, coded reasons with evidence) has a published schema, and a mock verdict stream validating against it exists so the live track can start without real detectors.
**Plans**: TBD

### Phase 2: Scenario Generator and Labeled Suites
**Goal**: Developers can produce reproducible, labeled spoof scenarios from recordings and group them into named suites with dev/test splits, clean runs, and hard negatives.
**Depends on**: Phase 1
**Requirements**: SCEN-01, SCEN-02, SCEN-03, SCEN-04, SCEN-05, SCEN-06, SCEN-07, SCEN-08, SCEN-09
**Success Criteria** (what must be TRUE):
  1. Generating a scenario twice from the same recording, attack spec, and seed produces byte-identical output, and a different seed produces different output.
  2. Developer can generate each attack type (ghost aircraft, altered path, replayed track, duplicate ICAO, gradual drift) from an attack spec, with magnitude configurable.
  3. Every scenario writes sidecar ground truth with per-message labels and per-attack intervals (onset, type, magnitude, attacker tier).
  4. Injected messages carry field statistics transplanted from real aircraft and RSSI set by an attacker RF model independent of claimed position, and a leakage probe test fails the build if injected messages can be separated from real ones by simple field statistics.
  5. Developer can build a named suite with a dev/test split, clean scenarios, and hard negatives (normal maneuvers and dropouts that must not alert).
**Plans**: TBD

### Phase 3: Plugin Host, Runner, and Evaluation
**Goal**: Developers can run any plugged-in detectors over a scenario suite deterministically and get a fair, trustworthy report, with baseline detectors proving the harness measures correctly.
**Depends on**: Phase 2 (suites to evaluate; the host and runner core need only Phase 1)
**Requirements**: PLUG-03, PLUG-04, PLUG-05, EVAL-01, EVAL-02, EVAL-03, EVAL-04, EVAL-05, EVAL-06, EVAL-07, EVAL-08, EVAL-09
**Success Criteria** (what must be TRUE):
  1. From the CLI, developer runs one or more detectors, loaded by entry point or by `path/to/file.py:Class`, over a suite and gets a run directory containing all outputs, including a per-observation verdict log that replay can later reuse.
  2. A detector that crashes is isolated and reported while the run continues for the other detectors and aircraft, and tests prove detectors cannot see ground-truth labels or wall-clock time.
  3. The report shows, per detector and per attack type, detection rate, false alarms per aircraft-hour, precision/F1 with confidence intervals, time-to-detect from attack onset, ROC/PR curves, and a detector by attack-type coverage matrix that marks "not evaluable" cells.
  4. Developer can compare multiple detectors side by side on the same suite, and every detector is judged through the same shared alert policy (threshold plus hysteresis).
  5. The built-in `always_trust` baseline scores 0% detection, the `random` baseline lands near chance, and rerunning the same suite with the same detectors reproduces identical metrics (golden regression test).
**Plans**: TBD

### Phase 4: Reference Detectors and Authoring Guide
**Goal**: Five reference plugins run through the harness to give baselines and show the framework works end to end, and a new detector author can follow a guide and testkit to add their own.
**Depends on**: Phase 3
**Requirements**: DET-01, DET-02, DET-03, DET-04, DET-05, PLUG-06
**Success Criteria** (what must be TRUE):
  1. The Kalman plausibility detector flags injected path and drift attacks in the evaluation report while staying quiet on normal maneuvers and stale positions in the clean and hard-negative scenarios.
  2. The duplicate-ICAO detector flags duplicate-ICAO scenarios using multi-evidence rules (no single anomaly alerts alone), and the NIC/NACp integrity detector flags inconsistent integrity fields.
  3. The RSSI-vs-distance detector fits its baseline on clean dev data only, is scored on the held-out test suite, and reports not applicable where RSSI is absent.
  4. The ensemble trust score appears in the side-by-side comparison next to each reference detector, and the coverage matrix honestly shows the attack types and tiers no detector can catch.
  5. A developer can follow the authoring guide and testkit to write a new detector and validate it without touching framework internals.
**Plans**: TBD

### Phase 5: Live Pipeline and Globe
**Goal**: The user can watch a dump1090-style feed (fake now, the professor's receiver later) flow through selected detectors onto the Cesium globe, with aircraft colored by trust and alerts that explain themselves.
**Depends on**: Phase 1 to start (build against mock verdicts); Phase 3 for wiring real detectors through the plugin host; Phase 4 for meaningful detector choices
**Requirements**: LIVE-01, LIVE-02, LIVE-03, LIVE-04, VIZ-01, VIZ-02, VIZ-03, VIZ-04, VIZ-05
**Success Criteria** (what must be TRUE):
  1. A fake TCP feed server replays a recording or scenario on dump1090's Beast (30005) and SBS (30003) ports with the original timing, and the relay ingests either one, runs the selected detectors, and streams results over WebSocket to the globe.
  2. The user can pick which detector's output colors the aircraft on the globe, shown as discrete trust bands with grey for unknown or insufficient data.
  3. Two aircraft sharing one ICAO address in a duplicate-ICAO scenario appear as two separate globe entities.
  4. The alerts panel lists flagged aircraft with the detector's reasons, and clicking an aircraft shows its per-detector scores and reasons.
  5. A detector that needs a capability the feed lacks (such as RSSI on SBS) shows as not applicable instead of scoring, and pointing the relay at the professor's receiver is a config change only.
**Plans**: TBD
**UI hint**: yes

### Phase 6: Replay and Run Viewer
**Goal**: The user can scrub any stored run or scenario on the globe, see where detectors were right or wrong, and trust that the globe agrees with the batch report.
**Depends on**: Phase 3 (run directories and verdict log), Phase 5 (globe); most useful after Phase 4
**Requirements**: REPL-01, REPL-02, REPL-03
**Success Criteria** (what must be TRUE):
  1. The user can load a stored run or scenario on the globe and control it with play, pause, and seek.
  2. In replay, the user can toggle a ground-truth overlay that marks true positives, false positives, and misses, and the overlay is not available in live mode.
  3. A parity test confirms that what the globe shows in replay (alerts and trust states) matches what the batch report measured for the same run.
**Plans**: TBD
**UI hint**: yes

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2 → 3 → 4 → 5 → 6. Phase 5 may run in parallel with Phases 2-4 once Phase 1 is complete (see Execution Notes).

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Contracts and Canonical Data | 0/TBD | Not started | - |
| 2. Scenario Generator and Labeled Suites | 0/TBD | Not started | - |
| 3. Plugin Host, Runner, and Evaluation | 0/TBD | Not started | - |
| 4. Reference Detectors and Authoring Guide | 0/TBD | Not started | - |
| 5. Live Pipeline and Globe | 0/TBD | Not started | - |
| 6. Replay and Run Viewer | 0/TBD | Not started | - |
