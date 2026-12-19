# Requirements: group-11-adsb-pipeline

**Defined:** 2026-12-10 (rewritten the same day for the IQ pipeline and database refocus)
**Core Value:** Raw radio samples from a file or a live SDR become aircraft on the 3D globe in real time, and the same decoded messages land in a normalized database that can run 24/7 across several antennas and receivers.

**How the requirements are grouped.** They follow the data: IQ source (IQ) → stream split (SPLIT) → decoder (DEC) → globe (VIZ) and, in parallel, the database (DB) → running it all day (OPS). DATA is Phase 1's finished canonical format, kept because the database loader is built on it. The old spoofing requirements (SCEN, PLUG, EVAL, METH, DET, SEL, REPL) are parked with their plan in `SpoofingTestSuite/planning/REQUIREMENTS.md`.

## v1 Requirements

### Canonical Format (done, Phase 1)

- [x] **DATA-01**: Developer can convert a recording (aircraft.json snapshots such as Group 10's `test.txt`, a Beast capture, or an SBS capture) into one canonical per-message JSONL format with event timestamps
- [x] **DATA-02**: Each recording carries a manifest (source, sha256, receiver location if known, synthetic flag, counts)
- [x] **DATA-03**: Recordings converted from sources without timestamps are flagged as synthetic-time

### IQ Source (the "mock socket stream")

- [x] **IQ-01**: Developer can replay a recorded IQ file at its real sample rate, or at a chosen multiple of it, to stdout, a named pipe (FIFO) or a TCP socket, and the replay keeps pace without drifting (measured: samples sent vs wall time)
- [x] **IQ-02**: A TCP IQ server serves a replayed file to any client that connects, the same way a networked SDR would, so downstream programs cannot tell replay from live
- [ ] **IQ-03**: Developer can read IQ live from a Pluto+ over the network (libiio `iiod`, or readsb's built-in Pluto driver as a fallback), and switching between file replay and live is a config change only
- [ ] **IQ-04**: Developer can inspect an IQ file (format, sample rate, centre frequency, length, signal level) and convert the formats we may receive (int16 at 12-bit scale, 8-bit unsigned, complex float32, SigMF, MATLAB) into the decoder's input format, with metadata in a manifest like Phase 1's
- [x] **IQ-05**: A synthetic IQ generator writes ADS-B bursts of known messages into IQ, so tests can check the whole pipeline against a known answer without real recordings

### Stream Splitting

- [x] **SPLIT-01**: One IQ stream feeds the raw-IQ recorder and the decoder at the same time using standard Linux tools (pipes, FIFOs, `tee`, `mbuffer`), and a slow disk does not stall the decoder (buffer size documented and tested)
- [x] **SPLIT-02**: Raw IQ written to disk during a live run is a valid file that the replayer (IQ-01) can play back and that decodes to the same messages
- [x] **SPLIT-03** (optional): Two decoders (for example readsb and dump1090-fa) run on the same IQ, and their outputs merge into one de-duplicated stream (readsb in network-only mode accepting Beast input from both). Done 2026-12-11: aircraft.json is de-duplicated per aircraft; the Beast stream keeps both copies, and the database stores each frame once

### Decoder

- [x] **DEC-01**: readsb, built from a pinned commit by a script that CI also runs, decodes the IQ stream and serves Beast (30005), SBS (30003) and aircraft.json (`--write-json`)
- [x] **DEC-02**: The decoder is chosen by config; dump1090-fa is the documented alternative, and any decoder that serves Beast works with the rest of the pipeline
- [x] **DEC-03**: An end-to-end known-answer test runs synthetic IQ (IQ-05) through the decoder and checks that the expected messages come out, in CI
- [x] **DEC-04**: readsb's aircraft database (`--db-file`) is wired in so aircraft.json carries registration and type, which the globe uses to pick 3D models

### Globe (Group 5's Spring 2025 app)

- [x] **VIZ-01**: Group 5's globe is copied into `web/` with credit (CREDITS.md entry naming the team, a header on every file we copy or derive, and a license note for each `.glb` model that says where it came from and under what terms)
- [x] **VIZ-02**: The globe shows the decoder's live aircraft instead of its 50 random planes, updating about once a second from readsb's aircraft.json, with time taken from the data rather than the browser clock
- [x] **VIZ-03**: Replaying an IQ file shows the same aircraft, at the same pace, as a live run would (checked with synthetic moving aircraft, `adsbt iq synth --traffic`; the professor's recording is still to come)
- [x] **VIZ-04**: Group 5's known display bugs are fixed in our copy (collision distances shown in metres but labelled NM; the unused separation setting) and the fixes are listed in `web/README.md`. Done 2026-12-11, plus two more found by the tests (pairs across grid-cell edges never compared; unknown types never checked). Not changed: Group 5's method skips head-on pairs (flagged in `web/README.md`)
- [x] **VIZ-05**: The globe still runs without a Cesium Ion token (offline imagery fallback), so demos do not depend on an account

### Database

- [x] **DB-01**: A normalized PostgreSQL schema stores each fact once: sites, receivers, antennas, decoders (name, version, options), capture sessions, IQ files, aircraft, aircraft types, callsigns, and messages, with positions, velocities, identification and integrity fields in their own tables keyed to the message
- [x] **DB-02**: The same transmitted message heard by several antennas or receivers is stored once, with one reception row per antenna (time and signal level), so multi-antenna data can be compared (design approved by Matthew, 2026-12-10)
- [x] **DB-03**: Schema changes are versioned migrations, and the schema is documented with a diagram and plain-language table descriptions
- [x] **DB-04**: A batch loader writes a canonical recording (Phase 1 format) or a Beast capture into the database, and loading the same input twice does not create duplicates
- [x] **DB-05**: A live writer reads the decoder's Beast stream and writes to the database while the globe displays the same data, and a slow or stopped database never slows or stops the display
- [x] **DB-06**: Example queries answer real questions (aircraft seen per hour per antenna, an aircraft's track over a time range, message rate and signal level per receiver), and each has a test on a small fixture
- [ ] **DB-07**: Database tests run in CI against a real PostgreSQL server

### Running 24/7

- [ ] **OPS-01**: The live pipeline reconnects by itself when the SDR, decoder or database drops, and nothing already written is lost or duplicated on restart
- [x] **OPS-02**: Several receivers and antennas feed one database at the same time, each tagged by its own ids
- [x] **OPS-03**: Message tables are partitioned by time and a retention setting drops or archives old partitions, so storage stays bounded
- [ ] **OPS-04**: The pipeline reports its health (messages per second per receiver, decoder up or down, database lag, dropped samples) in a form the team can watch

### Reading the Database Back (Phases 11-12, 2026-12-17)

- [x] **API-01**: A read-only API returns, for a time window, every aircraft's recent positions and one aircraft's track with speed and track, reading only the hourly partitions it needs
- [x] **API-02**: The API returns one aircraft's details: registration and type (from the aircraft database readsb uses), callsigns, latest state, messages and signal strength per antenna, and integrity
- [x] **API-03**: The globe reaches the API through its own server, and the API cannot change the database
- [x] **VIZ-06**: The globe draws a trail of the last minutes behind every aircraft, without lines across jumps (a replay starting again, a bad position)
- [x] **VIZ-07**: One click on an aircraft shows its history from the database; text that came over the air is never run as HTML

### Position Prediction (Phase 15, 2026-12-18)

- [x] **PRED-01**: Predictions are scored against stored tracks at fixed horizons with no access to later messages, per flight phase, along and across the track, and identically on every run
- [x] **PRED-02**: Methods that handle turns and noise are compared with dead reckoning on real data, with the uncertainty a method states checked against what happened
- [x] **PRED-03**: The selected altitude and heading broadcast by the autopilot are used to predict level-offs and the end of turns
- [x] **PRED-04**: The globe shows the predicted path of the clicked aircraft from the API

### Where the Signal Comes From and Spoofing (Phases 16-18, planned 2026-12-19)

- [x] **GEO-01**: Phase, gain and time difference between antennas are measured for every decoded message, not only parked aircraft, and stored with the aircraft's claimed position at that time
- [x] **GEO-02**: The baseline between two antennas (length and direction) and their fixed phase offset are fitted from aircraft by robust weighted least squares, and the fit is checked on a simulator with known geometry and on aircraft left out of the fit
- [x] **GEO-03**: The clock offset and rate between separate receivers are estimated from the arrival times of the same messages, with tests for any number of receivers (simulated until a second unit exists)
- [x] **SIG-01**: Each aircraft gets a score of how well the measured phase matches the phase expected from its claimed position, with the chance that a wrong direction matches by luck stated
- [x] **SIG-02**: Signal strength against distance is checked per antenna, with the path-loss fit made from the data
- [ ] **SIG-03**: The checks run on the live feed, are stored in the database, and are shown on the globe and in the click panel
- [ ] **SPF-01**: Fake aircraft are injected into the recorded IQ in software, as radio bursts from a chosen transmitter location with the right phase and delay at each antenna, with an answer key (no transmission)
- [ ] **SPF-02**: A detector combines signal checks (phase, strength), motion checks (forecast without broadcast intent, and whether the aircraft follows its own autopilot settings) and content checks (registry, duplicate addresses, integrity values)
- [ ] **SPF-03**: Each check and the combination are scored on the answer key: attacks caught, false alarms per hour on clean traffic, time to detect; chosen on a development set, reported on a test set
- [ ] **SPF-04**: A live demo replays the recording with injected spoofs, and the globe marks them with the reasons

### Calibration Drift (professor's suggestion 2026-12-15, goal set by Matthew 2026-12-16)

- [x] **CAL-01**: Aircraft on the ground are decoded to a position (surface CPR), given a reference point within 45 NM
- [x] **CAL-02**: Any number of IQ streams are listed in a config file and read sample-aligned; a file can be replaced by a live source without changing code
- [x] **CAL-03**: A simulator writes multi-stream IQ with known phase, gain and time drift
- [x] **CAL-04**: Phase, gain and time difference from the reference stream are measured per message of aircraft on the ground
- [x] **CAL-05**: Drift since a baseline is reported per stream and time window, with the number of planes used; missing or thin data is said so, never filled in
- [x] **CAL-06**: The detection method, its windows and its alert limits are set in the config file, and another method can be added without changing the rest

## v2 Requirements

### Analysis

- **ANA-01**: Queries and reports that separate old or badly configured avionics (low integrity fields, odd versions) from suspicious traffic
- **ANA-02**: Reconnect the parked spoofing test suite (`SpoofingTestSuite/`) to the database, so detectors can run on stored real traffic

### Replay from the database

- **RDB-01**: The globe can replay a stored time range from the database

### Stretch (professor's suggestions)

- **STR-01**: Port the IQ path to the U55C FPGA with MATLAB HDL Coder (contact: Manavi Chaudhry). Check the boundary with Group 9's FPGA work first.

## Out of Scope

| Feature | Reason |
|---------|--------|
| Writing our own decoder or demodulator | Group 9 builds decoders; the professor said to use off-the-shelf ones |
| Low-latency C++ decoding, latency benchmarks, camera fusion, FPGA | Group 9's work |
| RF transmission | Receive only |
| Spoofing detection, injection and detector comparison (for now) | Parked in `SpoofingTestSuite/`; returns as ANA-02 after the database |
| Extending Group 10's globe or reviving its Julia backend | The target globe is Group 5's; Group 10's project was removed on 2026-12-11 (Matthew), keeping only `test.txt` in `fixtures/hesperus/` |
| Multilateration / angle-of-arrival | Locating aircraft or antennas by timing or phase is not v1 |
| Correcting the IQ stream | Drift is only reported for now (Matthew, 2026-12-16) |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| DATA-01 | Phase 1 | Complete |
| DATA-02 | Phase 1 | Complete |
| DATA-03 | Phase 1 | Complete |
| IQ-01 | Phase 2 | Complete |
| IQ-02 | Phase 2 | Complete |
| IQ-03 | Phase 2 | Partial (no hardware yet) |
| IQ-04 | Phase 2 | Partial (MATLAB files pending) |
| IQ-05 | Phase 2 | Complete |
| DEC-01 | Phase 3 | Complete |
| DEC-02 | Phase 3 | Complete |
| DEC-03 | Phase 3 | Complete |
| DEC-04 | Phase 3 | Complete |
| SPLIT-01 | Phase 3 | Complete |
| SPLIT-02 | Phase 3 | Complete |
| SPLIT-03 | Phase 3 | Complete |
| VIZ-01 | Phase 4 | Complete |
| VIZ-02 | Phase 4 | Complete |
| VIZ-03 | Phase 4 | Complete |
| VIZ-04 | Phase 4 | Complete |
| VIZ-05 | Phase 4 | Complete |
| DB-01 | Phase 5 | Complete |
| DB-02 | Phase 5 | Complete |
| DB-03 | Phase 5 | Complete |
| DB-04 | Phase 5 | Complete |
| DB-06 | Phase 5 | Complete |
| DB-07 | Phase 5 | Pending |
| DB-05 | Phase 6 | Complete |
| OPS-01 | Phase 6 | Pending |
| OPS-02 | Phase 6 | Complete |
| OPS-03 | Phase 6 | Complete |
| OPS-04 | Phase 6 | Pending |
| CAL-01 | Phase 7 | Complete |
| CAL-02 | Phase 8 | Complete |
| CAL-03 | Phase 8 | Complete |
| CAL-04 | Phase 9 | Complete |
| CAL-05 | Phase 10 | Complete |
| CAL-06 | Phase 10 | Complete |
| API-01 | Phase 11 | Complete |
| API-02 | Phase 11 | Complete |
| API-03 | Phase 11 | Complete |
| VIZ-06 | Phase 12 | Complete |
| VIZ-07 | Phase 12 | Complete |
| PRED-01 | Phase 15 | Complete |
| PRED-02 | Phase 15 | Complete |
| PRED-03 | Phase 15 | Complete |
| PRED-04 | Phase 15 | Complete |
| GEO-01 | Phase 16 | Complete |
| GEO-02 | Phase 16 | Complete |
| GEO-03 | Phase 16 | Complete (Jatin, sim-clocks) |
| SIG-01 | Phase 17 | Complete |
| SIG-02 | Phase 17 | Complete |
| SIG-03 | Phase 17 | Pending |
| SPF-01 | Phase 18 | Pending |
| SPF-02 | Phase 18 | Pending |
| SPF-03 | Phase 18 | Pending |
| SPF-04 | Phase 18 | Pending |

**Coverage:**
- v1 requirements: 37 total
- Mapped to phases: 37
- Unmapped: 0 ✓

---
*Requirements defined: 2026-12-10*
*Last updated: 2026-12-11 after Phases 2-4 (IQ source, decoder and splitting, live globe) were completed and merged*
