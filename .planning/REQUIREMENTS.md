# Requirements: group-11-spoofing-visualization

**Defined:** 2026-12-10
**Core Value:** Any published spoofing-detection method can be plugged in and objectively, repeatably scored against tracked spoof injections, so the team can pick the best one on evidence and show it working live on the globe.

**How the requirements are grouped.** The test suite is four stages run in order: ingest data (DATA) → inject spoofs and track them (SCEN) → run the plugged-in algorithm (PLUG) → score detections against the tracked injections (EVAL). The published method library (DET, METH) is what gets plugged in, and the comparison (SEL) picks which method drives the live view. Everything after the suite (LIVE, VIZ, REPL) is unchanged in scope: the live pipeline, the globe, and replay.

## v1 Requirements

### Stage 1: Ingest Standard ADS-B Data

- [x] **DATA-01**: Developer can convert a recording (legacy `test.txt` aircraft.json snapshots, Beast capture, or SBS capture) into one canonical per-message JSONL format with event timestamps
- [x] **DATA-02**: Each recording carries a manifest (source, sha256, receiver location if known, synthetic flag, counts)
- [x] **DATA-03**: Recordings converted from sources without timestamps are flagged as synthetic-time

### Stage 2: Inject Spoofs and Track Them

The tracked record of every injected or changed message is the "answer key" (ground-truth labels).

- [ ] **SCEN-01**: Developer can generate a scenario from a recording + attack spec + seed, and the same inputs always produce byte-identical output
- [ ] **SCEN-02**: Scenario generator supports ghost aircraft injection
- [ ] **SCEN-03**: Scenario generator supports altered-path (trajectory modification) attacks on real aircraft
- [ ] **SCEN-04**: Scenario generator supports replay of previously recorded tracks
- [ ] **SCEN-05**: Scenario generator supports duplicate ICAO (masquerade) attacks
- [ ] **SCEN-06**: Scenario generator supports gradual-drift attacks with configurable magnitude
- [ ] **SCEN-07**: Every scenario writes sidecar ground-truth labels per message and per attack interval (onset, type, magnitude, attacker tier)
- [ ] **SCEN-08**: Injected messages use realistic field statistics transplanted from real aircraft, and an attacker RF model that sets RSSI independently of claimed position
- [ ] **SCEN-09**: Developer can build a named scenario suite with dev/test split, clean scenarios, and hard negatives

### Stage 3: Plug In an Algorithm

- [x] **PLUG-01**: Developer can write a detector as a Python class implementing a versioned plugin Protocol (name, required capabilities, update on observation, reset)
- [x] **PLUG-02**: A detector returns per-aircraft score (0..1), status (ok, warming, not applicable, error), and coded human-readable reasons with evidence
- [ ] **PLUG-03**: Detectors cannot see ground-truth labels or wall-clock time (enforced by architecture and tests)
- [ ] **PLUG-04**: Developer can load a detector by entry point or by `path/to/file.py:Class`
- [ ] **PLUG-05**: A crashing detector is isolated and reported without stopping the run
- [ ] **PLUG-06**: Developer has an authoring guide and testkit to validate a new detector

### Stage 4: Score Detections Against Tracked Injections

- [ ] **EVAL-01**: Developer can run one or more detectors (by name or method config file) over a scenario suite from the CLI and get a run directory with all outputs, including the method config and citation used
- [ ] **EVAL-02**: Report shows per detector and per attack type: detection rate, false alarms per aircraft-hour, precision/F1, with confidence intervals
- [ ] **EVAL-03**: Report shows time-to-detect from attack onset
- [ ] **EVAL-04**: Report shows ROC/PR curves over the alert threshold
- [ ] **EVAL-05**: Report shows a detector × attack-type coverage matrix including "not evaluable" cells
- [ ] **EVAL-06**: Developer can compare multiple detectors side by side on the same suite
- [ ] **EVAL-07**: Built-in `always_trust` and `random` baselines verify the harness (0% detection and near-chance respectively)
- [ ] **EVAL-08**: A shared alert policy (threshold plus hysteresis) applies to all detectors so comparisons are fair
- [ ] **EVAL-09**: Rerunning the same suite with the same detectors produces identical metrics (golden regression test)

### Published Method Library

Each method below is an existing technique from the literature, re-implemented as a plugin. "Adapted" means the paper's setup differs from ours (usually: the paper used several receivers or a larger dataset) and the config file says how. Sources are in `research/FEATURES.md`; verify each paper before freezing its plugin.

- [ ] **METH-01**: Each method is a plugin plus a TOML config file with a citation block (authors, title, venue, year, URL), a plain-language summary of how it works, the paper's reported results, what we adapted and why, and the tunable settings with the paper's values as defaults
- [ ] **METH-02**: One plugin can ship several configs (for example, a strict and a loose threshold); each config is scored as its own entry in the comparison
- [ ] **METH-03**: A method catalog (`methods/CATALOG.md`) lists every method considered, its data needs (positions, RSSI, integrity fields, raw frames), whether it is implemented, and for excluded methods the reason (needs several receivers, raw radio samples, or training data we lack)
- [ ] **DET-01**: Kinematic plausibility via Kalman filter innovation gating (single-receiver adaptation of Leonardi & Sirbu, "ADS-B Crowd-Sensor Network and Two-Step Kalman Filter for GNSS and ADS-B Cyber-Attack Detection", Sensors 2021), robust to normal maneuvers and stale positions
- [ ] **DET-02**: Duplicate-ICAO identity-conflict check (one address, two physically incompatible tracks), the standard check for the masquerade attack in the attack surveys (e.g. Strohmeier et al., "On the Security of the Automatic Dependent Surveillance-Broadcast Protocol", arXiv 1307.3664), using multi-evidence rules
- [ ] **DET-03**: NIC/NACp integrity-field consistency check, following how integrity fields are used to flag GNSS spoofing (Lo et al., Stanford GPS Lab, "Observations of Spoofing", ION ITM 2026); treated as a weak signal because an attacker can forge these fields
- [ ] **DET-04**: Signal strength vs claimed distance (single-receiver physical-layer IDS of Strohmeier, Lenders & Martinovic, "Intrusion Detection for Airborne Communication Using PHY-Layer Information", DIMVA 2015), with the baseline fitted on clean data only
- [ ] **DET-05**: Ensemble trust score combining the method plugins (transparent weighted or noisy-OR fusion, documented as our combination of published signals, not a new detector)

### Method Comparison and Selection

- [ ] **SEL-01**: Developer can run every method config in the library against the same test suite with one command and get a ranked leaderboard
- [ ] **SEL-02**: The rule for picking the winner is written down before the final run (for example: highest mean detection rate across attack types at no more than N false alarms per aircraft-hour) and applied automatically
- [ ] **SEL-03**: The winning method and config are recorded in a `live.toml` that the live relay loads by default, along with the run id that justified the choice
- [ ] **SEL-04**: Re-running the comparison on the same suite reproduces the same ranking

### Live Pipeline

- [ ] **LIVE-01**: Fake TCP feed server replays a recording or scenario on dump1090 ports (Beast 30005, SBS 30003) with original timing
- [ ] **LIVE-02**: Relay ingests a Beast or SBS TCP feed, runs the method chosen in `live.toml` (or any other the user selects), and streams results over WebSocket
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
- **RAW-02**: CPR reasonableness-test plugin (DO-260B position reasonableness test; ICAO APAC SURICG-7 WP11, "Positive Effect of CPR Reasonableness Test on ADS-B Security", 2022)

(Pulled into v1 as an inserted phase as soon as a raw Beast capture is available. The professor reportedly has multi-day Beast captures, so ask for one early.)

### Evaluation extras

- **EVX-01**: Magnitude sweep reports (detection rate vs spoof magnitude)
- **EVX-02**: Ensemble ablation report
- **EVX-03**: Published ML method plugin (Habler & Shabtai, "Using LSTM Encoder-Decoder Algorithm for Detecting Anomalous ADS-B Messages", Computers & Security 2018, arXiv 1711.10192), trained on clean dev data only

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
| Deep learning as the primary engine | Opaque; conflicts with human-readable reasons (a published ML method may still be compared as a v2 plugin) |
| Inventing new detection algorithms | The project measures published methods; adaptations are documented, not novel |
| Multi-receiver methods (MLAT, crowd-sensor trust such as Jansen et al. "Trust the Crowd", NDSS 2021) | One receiver only; listed as excluded in the method catalog |
| Raw radio sample (IQ / phase pattern) methods | We receive decoded data, not radio samples |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| DATA-01 | Phase 1 | Complete |
| DATA-02 | Phase 1 | Complete |
| DATA-03 | Phase 1 | Complete |
| PLUG-01 | Phase 1 | Complete |
| PLUG-02 | Phase 1 | Complete |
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
| METH-01 | Phase 4 | Pending |
| METH-02 | Phase 4 | Pending |
| METH-03 | Phase 4 | Pending |
| SEL-01 | Phase 4 | Pending |
| SEL-02 | Phase 4 | Pending |
| SEL-03 | Phase 4 | Pending |
| SEL-04 | Phase 4 | Pending |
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
- v1 requirements: 51 total
- Mapped to phases: 51
- Unmapped: 0 ✓

---
*Requirements defined: 2026-12-10*
*Last updated: 2026-12-10 after test-suite reframe (added METH-01..03, SEL-01..04; DET-01..05 now cite published methods)*
