# Roadmap: group-11-spoofing-visualization

## Overview

This roadmap builds an ADS-B spoofing test suite and then puts its winner on the live globe. The suite does four things per run: **ingest** standard ADS-B data, **inject** spoofs while tracking every message it adds or changes (the answer key), **run** whichever detection algorithm is plugged in, and **score** that algorithm's detections against the answer key. The algorithms are published methods from the literature, each saved as its own plugin and cited config. They are compared on the same suite, and the best one by a written rule drives the live view.

```
 recording / feed ──► 1. INGEST ──► 2. INJECT + TRACK ──► 3. RUN PLUGIN ──► 4. SCORE vs ANSWER KEY
                                         │ answer key ───────────────────────────────▲
                                                                                      │
                         method library (published papers) ──► compare ──► winner ──► live globe
```

Phase 1 freezes the shared contracts and builds stage 1 (ingest). Phase 2 is stage 2 (inject and track). Phase 3 is stages 3 and 4 (plugin host and scoring), checked by dumb baselines. Phase 4 fills the method library with published detectors and runs the comparison that picks the live default. Phase 5 is the live track: a fake dump1090 feed, a relay, and the existing Cesium globe colored by the selected method, with alerts and reasons. It needs only the Phase 1 contracts to start, so it can run alongside Phases 2-4 using mock verdicts. Phase 6 joins the two tracks so a stored run replays on the globe with an answer-key overlay that matches the batch report. Raw-frame injection and the CPR method are v2, pulled in as soon as a raw Beast capture is available.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [x] **Phase 1: Contracts and Ingest** - Suite stage 1: canonical recording format, manifests, and the versioned plugin and verdict contracts everything else builds on
- [ ] **Phase 2: Spoof Injection and Answer Key** - Suite stage 2: seeded, byte-reproducible spoof injection with every change tracked, grouped into dev/test suites
- [ ] **Phase 3: Plug-In Runner and Scoring** - Suite stages 3 and 4: deterministic CLI runner, isolated plugin host, fair shared alert policy, and the score report verified by baselines
- [ ] **Phase 4: Published Method Library and Comparison** - Published methods (Kalman, duplicate-ICAO, NIC/NACp, RSSI, ensemble) as cited plugin configs, a leaderboard, and a written rule that picks the live default
- [ ] **Phase 5: Live Pipeline and Globe** - Fake dump1090 feed to relay to Cesium globe, colored by the selected method's trust, with alerts and per-aircraft reasons
- [ ] **Phase 6: Replay and Run Viewer** - Replay stored runs on the globe with play/pause/seek and a ground-truth overlay that matches the batch report

## Execution Notes

**Two tracks, one join.**
- Test-suite track: 1 → 2 → 3 → 4 (critical path).
- Live track: 1 → 5. After Phase 1 freezes the contracts, Phase 5 can start in parallel with Phases 2-4 using mock verdicts that validate against the verdict schema. Its last plan (wiring real detectors through the plugin host) waits for Phase 3.
- Join: Phase 6 needs run directories from Phase 3 and the globe from Phase 5, and is most meaningful once Phase 4's detectors exist.
- Within the test-suite track, the plugin host and runner core in Phase 3 only need Phase 1 and may start alongside Phase 2, using a small handmade labeled fixture until the real suites land.

**Phase 1 skeleton work not tied to a requirement** (from research): uv project, CI import rules that keep detectors blind to recordings and labels, WebSocket verdict-envelope doc, and moving `group_10_project-main/cesium_app` to `web/` (the folder was renamed from `legacy/` in Phase 1). The `web/` move needs user confirmation before it happens.

**Research flags for plan-phase:**
- Phase 2: attacker model and tiers, grace window for detection credit, duplicate-ICAO credit rules, false-positive denominator (aircraft-hours).
- Phase 3: sign-off on the metric definitions above before the evaluator is frozen.
- Phase 4: verify each paper (read the full text, not search snippets) before freezing its plugin; decide the selection rule; duplicate-ICAO track splitting, RSSI baseline fit (first check that RSSI correlates with range on real data), Kalman maneuver handling.
- Phase 5: run a 1000-aircraft Cesium load test early. Do not copy the latent `coneEntity` bug in legacy `app.js`.

**Deferred to v2** (not in any phase): RAW-01, RAW-02 (raw Mode S frames and the CPR reasonableness-test method; pull into v1 as an inserted phase once a raw Beast capture arrives, and the professor reportedly has some), EVX-01..03 (EVX-03 is a published LSTM method), VZX-01.

## Phase Details

### Phase 1: Contracts and Ingest
**Goal**: The suite can ingest standard ADS-B data into one canonical format, and the plugin and verdict contracts are frozen, so the test-suite track and the live track can be built independently against them.
**In plain words**: Turn every kind of ADS-B data we might get into one common format, and agree on exactly what a detection algorithm receives and what it must answer.
**Depends on**: Nothing (first phase)
**Requirements**: DATA-01, DATA-02, DATA-03, PLUG-01, PLUG-02
**Success Criteria** (what must be TRUE):
  1. Developer can run a convert command on legacy `test.txt` and on Beast and SBS captures (fixture captures until a real one exists) and get canonical per-message JSONL with event timestamps.
  2. Every converted recording has a manifest recording source, sha256, receiver location if known, synthetic flag, and counts, and the `test.txt` conversion is flagged synthetic-time because the source has no timestamps.
  3. Developer can write a minimal detector as a Python class implementing the versioned plugin Protocol (name, required capabilities, update on observation, reset) and the type checker accepts it.
  4. A detector's return value (score 0..1, status of ok/warming/not applicable/error, coded reasons with evidence) has a published schema, and a mock verdict stream validating against it exists so the live track can start without real detectors.
**Plans**: 4 plans
- [x] 01-01-PLAN.md — Rename `legacy/` to `group_10_project-main/` (step 1, per Matthew), Python package skeleton, layer rules, CI
- [x] 01-02-PLAN.md — Canonical observation, capability enum, recording manifest, deterministic JSONL I/O, JSON Schemas
- [x] 01-03-PLAN.md — Converters for test.txt (inferred time), Beast and SBS captures; `adsbt convert`; fixtures
- [x] 01-04-PLAN.md — Detector Protocol and verdict contract, mypy-checked example, mock verdict stream, WebSocket envelope doc

### Phase 2: Spoof Injection and Answer Key
**Goal**: Developers can inject spoofs into recordings while tracking every injected or changed message as an answer key, reproducibly, and group the results into named suites with dev/test splits, clean runs, and hard negatives.
**In plain words**: Add fake aircraft and fake changes to real data, and write down exactly what we faked so we can grade detectors later.
**Depends on**: Phase 1
**Requirements**: SCEN-01, SCEN-02, SCEN-03, SCEN-04, SCEN-05, SCEN-06, SCEN-07, SCEN-08, SCEN-09
**Success Criteria** (what must be TRUE):
  1. Generating a scenario twice from the same recording, attack spec, and seed produces byte-identical output, and a different seed produces different output.
  2. Developer can generate each attack type (ghost aircraft, altered path, replayed track, duplicate ICAO, gradual drift) from an attack spec, with magnitude configurable.
  3. Every scenario writes sidecar ground truth with per-message labels and per-attack intervals (onset, type, magnitude, attacker tier).
  4. Injected messages carry field statistics transplanted from real aircraft and RSSI set by an attacker RF model independent of claimed position, and a leakage probe test fails the build if injected messages can be separated from real ones by simple field statistics.
  5. Developer can build a named suite with a dev/test split, clean scenarios, and hard negatives (normal maneuvers and dropouts that must not alert).
**Plans**: TBD

### Phase 3: Plug-In Runner and Scoring
**Goal**: Developers can plug any detector into a run over a suite, deterministically, and get a fair score report against the answer key, with baseline detectors proving the scorer measures correctly.
**In plain words**: Run an algorithm over the faked data and grade it: how many fakes it caught, how many real planes it wrongly flagged, and how quickly it noticed.
**Depends on**: Phase 2 (suites to evaluate; the host and runner core need only Phase 1)
**Requirements**: PLUG-03, PLUG-04, PLUG-05, EVAL-01, EVAL-02, EVAL-03, EVAL-04, EVAL-05, EVAL-06, EVAL-07, EVAL-08, EVAL-09
**Success Criteria** (what must be TRUE):
  1. From the CLI, developer runs one or more detectors, loaded by entry point or by `path/to/file.py:Class`, over a suite and gets a run directory containing all outputs, including a per-observation verdict log that replay can later reuse.
  2. A detector that crashes is isolated and reported while the run continues for the other detectors and aircraft, and tests prove detectors cannot see ground-truth labels or wall-clock time.
  3. The report shows, per detector and per attack type, detection rate, false alarms per aircraft-hour, precision/F1 with confidence intervals, time-to-detect from attack onset, ROC/PR curves, and a detector by attack-type coverage matrix that marks "not evaluable" cells.
  4. Developer can compare multiple detectors side by side on the same suite, and every detector is judged through the same shared alert policy (threshold plus hysteresis).
  5. The built-in `always_trust` baseline scores 0% detection, the `random` baseline lands near chance, and rerunning the same suite with the same detectors reproduces identical metrics (golden regression test).
**Plans**: TBD

### Phase 4: Published Method Library and Comparison
**Goal**: Published detection methods run through the suite as cited plugin configs, they are compared side by side, and a written rule picks the method that drives the live globe. A new method author can follow a guide and testkit to add another.
**In plain words**: Re-implement detection methods from papers, grade them all on the same test, and pick the best one for the live map.
**Depends on**: Phase 3
**Requirements**: METH-01, METH-02, METH-03, DET-01, DET-02, DET-03, DET-04, DET-05, PLUG-06, SEL-01, SEL-02, SEL-03, SEL-04
**Success Criteria** (what must be TRUE):
  1. Every implemented method has a config file with its citation, a plain-language summary, the paper's reported results, and a list of adaptations, and the method catalog also lists considered-but-excluded methods with the reason.
  2. The Kalman plausibility method flags injected path and drift attacks while staying quiet on normal maneuvers and stale positions in the clean and hard-negative scenarios; the duplicate-ICAO method flags masquerade scenarios using multi-evidence rules; the NIC/NACp method flags inconsistent integrity fields.
  3. The RSSI-vs-distance method fits its baseline on clean dev data only, is scored on the held-out test suite, and reports not applicable where RSSI is absent.
  4. One command runs every method config on the same suite and produces a leaderboard, with the ensemble shown next to each single method and the coverage matrix honestly showing attack types no method catches.
  5. The selection rule, written before the final run, picks a winner automatically, records it in `live.toml` with the justifying run id, and re-running reproduces the same ranking.
  6. A developer can follow the authoring guide and testkit to add a new published method and validate it without touching framework internals.
**Plans**: TBD

### Phase 5: Live Pipeline and Globe
**Goal**: The user can watch a dump1090-style feed (fake now, the professor's receiver later) flow through the winning method (or any other they pick) onto the Cesium globe, with aircraft colored by trust and alerts that explain themselves.
**In plain words**: Show the chosen detector working live on the 3D map.
**Depends on**: Phase 1 to start (build against mock verdicts); Phase 3 for wiring real detectors through the plugin host; Phase 4 for the selected default (`live.toml`)
**Requirements**: LIVE-01, LIVE-02, LIVE-03, LIVE-04, VIZ-01, VIZ-02, VIZ-03, VIZ-04, VIZ-05
**Success Criteria** (what must be TRUE):
  1. A fake TCP feed server replays a recording or scenario on dump1090's Beast (30005) and SBS (30003) ports with the original timing, and the relay ingests either one, runs the selected detectors, and streams results over WebSocket to the globe.
  2. The globe starts on the method chosen in `live.toml`, the user can switch to any other method's output, and aircraft show as discrete trust bands with grey for unknown or insufficient data.
  3. Two aircraft sharing one ICAO address in a duplicate-ICAO scenario appear as two separate globe entities.
  4. The alerts panel lists flagged aircraft with the detector's reasons, and clicking an aircraft shows its per-detector scores and reasons.
  5. A detector that needs a capability the feed lacks (such as RSSI on SBS) shows as not applicable instead of scoring, and pointing the relay at the professor's receiver is a config change only.
**Plans**: 6 plans
- [ ] 05-01-PLAN.md — Fake dump1090 feed server: Beast, SBS and test-only obs protocols, original timing, loop by reconnect (wave 1)
- [ ] 05-02-PLAN.md — Relay input: TCP/UDP source adapters, capabilities per feed, feed chosen in receiver.toml, `adsbt capture` (wave 1)
- [ ] 05-03-PLAN.md — Relay core: duplicate-ICAO tracker, capability gate, shared alert policy, 1 Hz WebSocket snapshots, session log, mock detectors (wave 2)
- [ ] 05-04-PLAN.md — Globe: copy Group 10 Hesperus into web/ with credit, trust bands, track_id keys, method switcher, offline mode, 1000-aircraft load test (wave 1)
- [ ] 05-05-PLAN.md — Alerts and details panels, end-to-end Playwright test, one-command demo (wave 3)
- [ ] 05-06-PLAN.md — Real detectors through the Phase 3 host, live.toml default, professor's receiver (wave 4; gated on Phases 3-4 and feed details)
**UI hint**: yes

### Phase 6: Replay and Run Viewer
**Goal**: The user can scrub any stored run or scenario on the globe, see where detectors were right or wrong against the answer key, and trust that the globe agrees with the batch report.
**In plain words**: Play back a graded test on the map and see each catch, miss, and false alarm.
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
| 1. Contracts and Ingest | 4/4 | Complete (in review) | 2026-12-10 |
| 2. Spoof Injection and Answer Key | 0/TBD | Not started | - |
| 3. Plug-In Runner and Scoring | 0/TBD | Not started | - |
| 4. Published Method Library and Comparison | 0/TBD | Not started | - |
| 5. Live Pipeline and Globe | 0/6 | Planned | - |
| 6. Replay and Run Viewer | 0/TBD | Not started | - |
