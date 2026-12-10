# group-11-spoofing-visualization

## What This Is

A testing framework for ADS-B spoofing-detection algorithms, built by UIUC Group 11. It lets the team plug in a detection algorithm, run it against labeled scenarios (real recordings with injected spoofs such as ghosts, altered paths, replays, and duplicate ICAO addresses), and get repeatable metrics on how well it catches each attack type. The same algorithms can also run live against a dump1090 feed (first a fake TCP replay feed, later the professor's receiver), with their per-aircraft trust outputs shown on a 3D Cesium globe with alerts and replay.

## Core Value

Any spoofing-detection algorithm can be plugged in and objectively, repeatably measured against labeled spoof scenarios, with results visible both as metrics and live on the globe.

## Requirements

### Validated

- ✓ 3D Cesium globe renders aircraft from a WebSocket feed (ws://localhost:8080/ws) — legacy Hesperus (`legacy/cesium_app`)
- ✓ Demo feed replays recorded aircraft.json-style snapshots over WebSocket — legacy `dummy-dump1090-server.js` + `test.txt`

### Active

**Framework core**
- [ ] Detector plugin interface: an algorithm receives ADS-B messages/aircraft state and returns a per-aircraft score plus human-readable reasons and evidence
- [ ] Test runner that replays a scenario through one or more plugged-in detectors deterministically (message timestamps, not wall clock)
- [ ] Evaluation report per detector and attack type: detection rate, false positive rate, precision/F1, time-to-detect, ROC over threshold
- [ ] Side-by-side comparison of multiple detectors on the same scenario set

**Test data (means, not the product)**
- [ ] Python scenario generator that injects labeled spoofs into existing recordings: ghost aircraft, altered paths, replayed tracks, duplicate ICAO (attack magnitude configurable)
- [ ] Per-message ground-truth labels for every scenario
- [ ] Scenario library: named, versioned, reproducible from a seed

**Reference detectors (example algorithms under test)**
- [ ] Kalman-filter physical plausibility, RSSI vs distance, CPR consistency, duplicate ICAO, NIC/NACp integrity, plus a fused trust score

**Live and visual**
- [ ] Live pipeline: dump1090 TCP feed (SBS 30003 and/or Beast 30005) → relay → detectors → WebSocket → globe
- [ ] Fake TCP feed server that replays recordings or scenarios on dump1090's ports
- [ ] Globe colors aircraft by a selected detector's trust output
- [ ] Alerts panel lists flagged aircraft with reasons
- [ ] Replay mode to scrub through a scenario, with optional ground-truth overlay

### Out of Scope

- RF transmission of spoofed signals — software-only injection; transmitting on 1090 MHz is illegal and unnecessary
- Low-latency C++ decoder and latency benchmarks — Group 9's work
- Camera fusion — Group 9's work
- FPGA work — Group 9's work
- Fixing or reviving the legacy Julia backend — replaced by the new relay; kept only as reference
- Owning or operating receiver hardware — the professor owns the receiver and streams the data

## Context

- Builds on "Hesperus", a Spring 2025 UIUC ADS-B tracker, copied into `legacy/` (original untouched in ~/Downloads/group_10_project-main).
- Legacy pipeline: Raspberry Pi RTL-SDR → dump1090-fa → Julia backend polling aircraft.json over SSH (broken) → Cesium/Vite 3D globe in `legacy/cesium_app` via ws://localhost:8080/ws. The demo only works with `dummy-dump1090-server.js` replaying `cesium_app/src/test.txt` (aircraft.json-style JSON lines with hex, rssi, alt_baro, nac_p, nic_baro, sil, etc.).
- The professor will stream receiver data over TCP/UDP using dump1090's standard outputs (port 30003 SBS/BaseStation text, port 30005 Beast binary). Exact host, port, and protocol are not known yet.
- Recorded data in `test.txt` is decoded aircraft.json snapshots, not raw Mode S frames. CPR consistency checks need raw position messages (Beast/raw), so raw recordings will be needed for that detector.
- Group 9 works on the same receiver feed with a different focus (low-latency decoding, benchmarks, camera fusion, FPGA). This project must stay clearly distinct: trust scoring, spoof test suite, and trust visualization.

## Constraints

- **Data source**: Build against a fake TCP feed replaying recorded data until the professor's connection details arrive — avoids blocking on hardware access
- **Legal/safety**: No RF transmission; spoofing exists only as injected data in files and feeds
- **Scope**: Must not overlap Group 9's deliverables
- **Frontend**: Reuse the existing Cesium/Vite globe rather than rewriting it
- **Language**: Python for framework, scenario generator, and detectors (decision from Matthew)

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Start from Hesperus code in `legacy/`, leave original untouched | Keeps working globe and demo feed as starting point | — Pending |
| Replace Julia backend with a new TCP → WebSocket relay | Legacy backend is broken and polls over SSH | — Pending |
| Product is a testing framework for detection algorithms; spoof injection only produces test data | Matthew's steer (2026-12-10) | — Pending |
| Python scenario generator over existing recordings, no RF | Legal, repeatable, produces labeled ground truth | — Pending |
| Ship reference detectors (Kalman, RSSI, CPR, dup ICAO, NIC/NACp) as plugins under test | Proves the framework end to end and gives baselines | — Pending |
| Own git repo in ~/group-11-adsb-spoofing | Home folder repo was accidental and removed | ✓ Good |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd-complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-12-10 after initialization*
