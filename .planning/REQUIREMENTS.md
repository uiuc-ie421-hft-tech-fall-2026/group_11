# Requirements: group-11-spoofing-visualization

**Defined:** 2026-12-10
**Core Value:** Any spoofing-detection algorithm can be plugged in and objectively, repeatably measured against labeled spoof scenarios, with results visible both as metrics and live on the globe.

## v1 Requirements

### Data Model and Recordings

- [ ] **DATA-01**: Developer can convert a recording (legacy `test.txt` aircraft.json snapshots, Beast capture, or SBS capture) into one canonical per-message JSONL format with event timestamps
- [ ] **DATA-02**: Each recording carries a manifest (source, sha256, receiver location if known, synthetic flag, counts)
- [ ] **DATA-03**: Recordings converted from sources without timestamps are flagged as synthetic-time

### Scenarios (labeled test data)

- [ ] **SCEN-01**: Developer can generate a scenario from a recording + attack spec + seed, and the same inputs always produce byte-identical output
- [ ] **SCEN-02**: Scenario generator supports ghost aircraft injection
- [ ] **SCEN-03**: Scenario generator supports altered-path (trajectory modification) attacks on real aircraft
- [ ] **SCEN-04**: Scenario generator supports replay of previously recorded tracks
- [ ] **SCEN-05**: Scenario generator supports duplicate ICAO (masquerade) attacks
- [ ] **SCEN-06**: Scenario generator supports gradual-drift attacks with configurable magnitude
- [ ] **SCEN-07**: Every scenario writes sidecar ground-truth labels per message and per attack interval (onset, type, magnitude, attacker tier)
- [ ] **SCEN-08**: Injected messages use realistic field statistics transplanted from real aircraft, and an attacker RF model that sets RSSI independently of claimed position
- [ ] **SCEN-09**: Developer can build a named scenario suite with dev/test split, clean scenarios, and hard negatives

### Plugin API

- [ ] **PLUG-01**: Developer can write a detector as a Python class implementing a versioned plugin Protocol (name, required capabilities, update on observation, reset)
- [ ] **PLUG-02**: A detector returns per-aircraft score (0..1), status (ok, warming, not applicable, error), and coded human-readable reasons with evidence
- [ ] **PLUG-03**: Detectors cannot see ground-truth labels or wall-clock time (enforced by architecture and tests)
- [ ] **PLUG-04**: Developer can load a detector by entry point or by `path/to/file.py:Class`
- [ ] **PLUG-05**: A crashing detector is isolated and reported without stopping the run
- [ ] **PLUG-06**: Developer has an authoring guide and testkit to validate a new detector

### Runner and Evaluation

- [ ] **EVAL-01**: Developer can run one or more detectors over a scenario suite from the CLI and get a run directory with all outputs
- [ ] **EVAL-02**: Report shows per detector and per attack type: detection rate, false alarms per aircraft-hour, precision/F1, with confidence intervals
- [ ] **EVAL-03**: Report shows time-to-detect from attack onset
- [ ] **EVAL-04**: Report shows ROC/PR curves over the alert threshold
- [ ] **EVAL-05**: Report shows a detector × attack-type coverage matrix including "not evaluable" cells
- [ ] **EVAL-06**: Developer can compare multiple detectors side by side on the same suite
- [ ] **EVAL-07**: Built-in `always_trust` and `random` baselines verify the harness (0% detection and near-chance respectively)
- [ ] **EVAL-08**: A shared alert policy (threshold plus hysteresis) applies to all detectors so comparisons are fair
- [ ] **EVAL-09**: Rerunning the same suite with the same detectors produces identical metrics (golden regression test)

### Reference Detectors

- [ ] **DET-01**: Kalman-filter physical plausibility detector, robust to normal maneuvers and stale positions
- [ ] **DET-02**: Duplicate-ICAO detector using multi-evidence rules
- [ ] **DET-03**: NIC/NACp integrity detector
- [ ] **DET-04**: RSSI-vs-distance detector with a baseline fitted on clean data
- [ ] **DET-05**: Ensemble trust score combining the reference detectors

### Live Pipeline

- [ ] **LIVE-01**: Fake TCP feed server replays a recording or scenario on dump1090 ports (Beast 30005, SBS 30003) with original timing
- [ ] **LIVE-02**: Relay ingests a Beast or SBS TCP feed, runs selected detectors, and streams results over WebSocket
- [ ] **LIVE-03**: Detectors that need a capability the feed lacks (e.g. RSSI on SBS) report "not applicable" instead of scoring
- [ ] **LIVE-04**: Switching from the fake feed to the professor's receiver is a config change only

### Globe Visualization

- [ ] **VIZ-01**: User can choose which detector's output colors the aircraft on the globe
- [ ] **VIZ-02**: Aircraft are colored by discrete trust bands, with grey for unknown or insufficient data
- [ ] **VIZ-03**: Aircraft are tracked by track id, so two aircraft sharing an ICAO show as two entities
- [ ] **VIZ-04**: Alerts panel lists flagged aircraft with the detector's reasons
- [ ] **VIZ-05**: Clicking an aircraft shows its per-detector scores and reasons

### Replay

- [ ] **REPL-01**: User can replay a stored run or scenario on the globe with play, pause, and seek
- [ ] **REPL-02**: In replay, user can toggle a ground-truth overlay showing true/false positives and misses
- [ ] **REPL-03**: What the globe shows in replay matches what the batch report measured (parity test)

## v2 Requirements

### Raw Frames and CPR

- **RAW-01**: Scenario generator emits valid raw Mode S frames (DF17, CRC-24, CPR encoding), validated by round-trip decode
- **RAW-02**: CPR position-consistency detector

(Pulled into v1 if a raw Beast capture becomes available early.)

### Evaluation extras

- **EVX-01**: Magnitude sweep reports (detection rate vs spoof magnitude)
- **EVX-02**: Ensemble ablation report
- **EVX-03**: ML baseline detector

### Visualization extras

- **VZX-01**: Per-aircraft trust timeline chart

## Out of Scope

| Feature | Reason |
|---------|--------|
| RF transmission of spoofed signals | Illegal on 1090 MHz and unnecessary; injection is software-only |
| Multilateration / TDOA | Needs 3+ synchronized receivers; only one receiver available |
| Jamming / flooding at RF level | RF-level attacks, not testable in software |
| Low-latency C++ decoder, latency benchmarks | Group 9's work |
| Camera fusion, FPGA | Group 9's work |
| Reviving legacy Julia backend | Replaced by Python relay |
| Deep learning as the primary engine | Opaque; conflicts with human-readable reasons |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| DATA-01 | Phase 1 | Pending |
| DATA-02 | Phase 1 | Pending |
| DATA-03 | Phase 1 | Pending |
| PLUG-01 | Phase 1 | Pending |
| PLUG-02 | Phase 1 | Pending |
| SCEN-01 | Phase 2 | Pending |
| SCEN-02 | Phase 2 | Pending |
| SCEN-03 | Phase 2 | Pending |
| SCEN-04 | Phase 2 | Pending |
| SCEN-05 | Phase 2 | Pending |
| SCEN-06 | Phase 2 | Pending |
| SCEN-07 | Phase 2 | Pending |
| SCEN-08 | Phase 2 | Pending |
| SCEN-09 | Phase 2 | Pending |
| PLUG-03 | Phase 3 | Pending |
| PLUG-04 | Phase 3 | Pending |
| PLUG-05 | Phase 3 | Pending |
| EVAL-01 | Phase 3 | Pending |
| EVAL-02 | Phase 3 | Pending |
| EVAL-03 | Phase 3 | Pending |
| EVAL-04 | Phase 3 | Pending |
| EVAL-05 | Phase 3 | Pending |
| EVAL-06 | Phase 3 | Pending |
| EVAL-07 | Phase 3 | Pending |
| EVAL-08 | Phase 3 | Pending |
| EVAL-09 | Phase 3 | Pending |
| DET-01 | Phase 4 | Pending |
| DET-02 | Phase 4 | Pending |
| DET-03 | Phase 4 | Pending |
| DET-04 | Phase 4 | Pending |
| DET-05 | Phase 4 | Pending |
| PLUG-06 | Phase 4 | Pending |
| LIVE-01 | Phase 5 | Pending |
| LIVE-02 | Phase 5 | Pending |
| LIVE-03 | Phase 5 | Pending |
| LIVE-04 | Phase 5 | Pending |
| VIZ-01 | Phase 5 | Pending |
| VIZ-02 | Phase 5 | Pending |
| VIZ-03 | Phase 5 | Pending |
| VIZ-04 | Phase 5 | Pending |
| VIZ-05 | Phase 5 | Pending |
| REPL-01 | Phase 6 | Pending |
| REPL-02 | Phase 6 | Pending |
| REPL-03 | Phase 6 | Pending |

**Coverage:**
- v1 requirements: 44 total
- Mapped to phases: 44
- Unmapped: 0 ✓

---
*Requirements defined: 2026-12-10*
*Last updated: 2026-12-10 after roadmap creation*
