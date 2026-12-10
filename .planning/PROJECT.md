# group-11-spoofing-visualization

## What This Is

A test suite for ADS-B spoofing-detection algorithms, built by UIUC Group 11. One run of the suite does four things:

1. **Ingest** standard ADS-B data (recordings or a dump1090-style feed in Beast, SBS, or aircraft.json form).
2. **Inject** spoofs into that data (ghost aircraft, altered paths, replayed tracks, duplicate ICAO addresses, slow drift) and keep a record of every message it added or changed. That record is the answer key.
3. **Run** whichever detection algorithm is plugged in for that run.
4. **Score** the algorithm's detections against the answer key: what it caught, what it missed, what it flagged by mistake, and how fast it noticed.

The algorithms are not our inventions. They are published detection methods from papers, each saved as its own plugin plus a config file that cites the paper. We run all of them through the same suite, compare their scores, and the best one drives the live view: a 3D Cesium globe that colors each aircraft by how trustworthy it looks, fed first by a fake TCP replay feed and later by the professor's receiver.

## How It Works, in Plain Words

ADS-B is the radio message every airliner broadcasts about itself ("I am aircraft A1B2C3, I'm here, at this altitude, going this fast"). Nothing in the message proves it is real, so anyone with a radio could broadcast fake aircraft. That is "spoofing". We never transmit anything. We only add fake messages to data files and feeds in software.

Real spoofing attacks are rare in recorded data, so researchers test detectors the same way we will: take real traffic, add fake messages on purpose, and since you know exactly which ones you added, you can check whether the detector found them. Our test suite automates that loop and keeps it fair, so every method is judged on the same data with the same rules.

## Core Value

Any published spoofing-detection method can be plugged in and objectively, repeatably scored against tracked spoof injections, so the team can pick the best one on evidence and show it working live on the globe.

## Requirements

### Validated

- ✓ 3D Cesium globe renders aircraft from a WebSocket feed (ws://localhost:8080/ws) — legacy Hesperus (`group_10_project-main/cesium_app`)
- ✓ Demo feed replays recorded aircraft.json-style snapshots over WebSocket — legacy `dummy-dump1090-server.js` + `test.txt`

### Active

**Stage 1: Ingest standard ADS-B data**
- [ ] Convert recordings (legacy `test.txt` aircraft.json snapshots, Beast captures, SBS captures) into one canonical per-message format with event timestamps and a manifest
- [ ] The same ingest code also reads a live TCP feed, so the suite and the live view see data the same way

**Stage 2: Inject spoofs and track them**
- [ ] Inject ghost aircraft, altered paths, replayed tracks, duplicate ICAO, and gradual drift, with configurable strength
- [ ] Every injected or modified message is tracked in a separate answer-key file (which message, which attack, when it started, how strong)
- [ ] Runs are reproducible from a seed, and grouped into named suites with clean runs and tricky "should not alert" cases

**Stage 3: Plug in an algorithm for the run**
- [ ] Plugin interface: an algorithm receives messages and returns a per-aircraft score plus human-readable reasons
- [ ] Algorithms cannot see the answer key or the wall clock
- [ ] The algorithm for a run is chosen by name or config file on the command line

**Stage 4: Score detections against tracked injections**
- [ ] Report per algorithm and attack type: detection rate, false alarms, precision/F1, time-to-detect, ROC over threshold
- [ ] Sanity baselines (`always_trust`, `random`) prove the scorer works
- [ ] Same inputs give the same scores every time

**Published method library**
- [ ] Each published detection method is its own plugin with a config file that cites the paper, says what was adapted, and lists its tunable settings
- [ ] Methods that need hardware we do not have (several receivers, raw radio samples) are listed as excluded with the reason
- [ ] Side-by-side comparison of all methods on the same suite, and a written, repeatable rule for picking the winner

**Live view**
- [ ] Fake TCP feed server replays recordings or injected suites on dump1090's ports; switching to the professor's feed is a config change
- [ ] Live relay runs the selected (best-scoring) method by default, and the user can switch methods
- [ ] Globe colors aircraft by trust, alerts panel shows reasons, replay mode with an answer-key overlay

### Out of Scope

- Inventing new detection algorithms — the project measures published methods; any adaptation is documented against the paper
- RF transmission of spoofed signals — software-only injection; transmitting on 1090 MHz is illegal and unnecessary
- Methods that need several synchronized receivers (multilateration, crowd-sensor verification) or raw radio samples (phase/IQ fingerprinting) — one receiver, decoded data only; listed in the method catalog as excluded
- Low-latency C++ decoder and latency benchmarks — Group 9's work
- Camera fusion — Group 9's work
- FPGA work — Group 9's work
- Fixing or reviving the legacy Julia backend — replaced by the new relay; kept only as reference
- Owning or operating receiver hardware — the professor owns the receiver and streams the data

## Context

- Builds on "Hesperus", a Spring 2025 UIUC ADS-B tracker, copied into `group_10_project-main/` (originally `legacy/`; original untouched in ~/Downloads/group_10_project-main).
- Legacy pipeline: Raspberry Pi RTL-SDR → dump1090-fa → Julia backend polling aircraft.json over SSH (broken) → Cesium/Vite 3D globe in `group_10_project-main/cesium_app` via ws://localhost:8080/ws. The demo only works with `dummy-dump1090-server.js` replaying `cesium_app/src/test.txt` (aircraft.json-style JSON lines with hex, rssi, alt_baro, nac_p, nic_baro, sil, etc.).
- The professor streams receiver data over TCP/UDP using dump1090's standard outputs (port 30003 SBS/BaseStation text, port 30005 Beast binary). Exact host, port, and protocol are not known yet, so development uses replayed data. The professor is reported to hold multi-day Beast captures; one would unlock the raw-frame track.
- Recorded data in `test.txt` is decoded aircraft.json snapshots, not raw Mode S frames. CPR consistency checks (a published standard check on how positions are encoded) need raw Beast data.
- Inject-then-score is the standard method in the research literature (see `research/FEATURES.md`). Candidate published methods that fit one receiver and decoded data are listed in REQUIREMENTS.md under the method library.
- Group 9 works on the same receiver feed with a different focus (low-latency decoding, benchmarks, camera fusion, FPGA). This project stays distinct: a spoof test suite, a comparison of published detectors, and a trust visualization.

## Constraints

- **Data source**: Build against a fake TCP feed replaying recorded data until the professor's connection details arrive — avoids blocking on hardware access
- **Legal/safety**: No RF transmission; spoofing exists only as injected data in files and feeds
- **Scope**: Must not overlap Group 9's deliverables
- **Frontend**: Reuse the existing Cesium/Vite globe rather than rewriting it
- **Language**: Python for framework, scenario generator, and detectors (decision from Matthew)
- **Methods**: Detection logic comes from published sources, each with a citation; deviations are written down
- **Attribution**: Cite everything; credit work reused from previous class groups (Group 10 Hesperus) by name in `CREDITS.md` and where it is used (Matthew, 2026-12-10; see `.planning/CONVENTIONS.md`)

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Start from Hesperus code in `group_10_project-main/` (was `legacy/`), leave original untouched | Keeps working globe and demo feed as starting point | — Pending |
| Replace Julia backend with a new TCP → WebSocket relay | Legacy backend is broken and polls over SSH | — Pending |
| Product is a test suite: ingest → inject (tracked) → run plugged-in algorithm → score vs answer key | Matthew's reframe (2026-12-10): keep the plan's scope, sharpen the framing | — Pending |
| Detection algorithms are published methods, one plugin + cited config each, not new inventions | Matthew (2026-12-10); makes results comparable to the literature | — Pending |
| Best-scoring method from the comparison drives the live globe by default | Matthew (2026-12-10); choice is made on evidence, and is re-runnable | — Pending |
| Python scenario generator over existing recordings, no RF | Legal, repeatable, produces labeled ground truth | — Pending |
| Cite everything, especially work from previous groups | Matthew (2026-12-10); academic honesty and traceable results | ✓ Adopted (CREDITS.md, CONVENTIONS.md) |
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
*Last updated: 2026-12-10 after test-suite reframe*
