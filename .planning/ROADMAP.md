# Roadmap: group-11-adsb-pipeline

## Overview

This roadmap builds a live ADS-B pipeline from raw radio samples to a 3D globe and a database:

```
                                         ┌──► 4. GLOBE (Group 5's app, real time)
 2. IQ SOURCE ──► 3. SPLIT ──► 3. DECODER┤
 file replay        │          (readsb)  └──► 5. DATABASE (normalized PostgreSQL)
 or live Pluto+     └──► raw IQ to disk           6. ...running 24/7, many receivers
```

Phase 1 (done) gave us one common message format and readers for the decoder's output formats.
Phase 2 builds the IQ source: a recorded file played back at real speed, behaving like a live
radio. Phase 3 puts an off-the-shelf decoder (readsb) behind it and splits the IQ stream so raw
samples are also saved. Phase 4 puts the decoded aircraft on Group 5's globe; at the end of Phase 4
the professor's first goal is met (recorded IQ replayed live on the globe). Phase 5 designs the
normalized database and loads recorded data into it. Phase 6 writes to the database live, in
parallel with the globe, and makes the whole thing run all day with several receivers.

The professor's priority order (2026-12-10) is (1) IQ → decoder → globe, (2) stream splitting,
(3) database. Splitting is small enough to sit in Phase 3 next to the decoder, so the order of
phases matches his. The database is the main contribution and gets two phases.

Spoofing work is parked in `SpoofingTestSuite/` (its old roadmap is
`SpoofingTestSuite/planning/ROADMAP.md`). It comes back as v2 analysis (ANA-02) once real traffic
is in the database.

## Phases

- [x] **Phase 1: Contracts and Ingest** - Common message format, manifests, and readers for Beast, SBS and aircraft.json (the decoder's output formats)
- [x] **Phase 2: IQ Replay Source** - Play a recorded IQ file at real speed to a pipe or socket so it looks like a live SDR; read a live Pluto+ by config
- [x] **Phase 3: Decoder and Stream Splitting** - readsb decodes the IQ stream; raw IQ is saved to disk at the same time; optional second decoder merged
- [x] **Phase 4: Live Globe (Group 5)** - Group 5's globe copied in with credit and fed by the decoder in real time
- [ ] **Phase 5: Normalized Database** - PostgreSQL schema, migrations, batch loader and example queries
- [ ] **Phase 6: Live Database Writer and 24/7 Operation** - Decoder output written to the database in parallel with the globe; reconnects, many receivers, partitions, health

## Execution Notes

- **Order.** 1 → 2 → 3 → 4 is the path to the professor's first goal. Phase 5 needs only Phase 1
  (it loads recordings and Beast captures), so it can start in parallel with Phases 2-4 if the team
  wants to split up. Phase 6 needs Phases 3 and 5.
- **Group 5's code.** Matthew approved copying it into the repo with credit (2026-12-10). It is
  only on Matthew's Mac (`~/Downloads/group-05-adsb-before-us`), so the first task of Phase 4 copies
  it from his machine into `web/`. Before committing, list every `.glb` model's origin and license;
  any model whose license does not allow redistribution is left out of the repo and fetched by a
  setup script instead (or replaced by a free model).
- **Inputs we still need from the professor:** his recorded IQ file (13 minutes, Pluto+ near
  Willis Tower: exact format, sample rate, centre frequency), the Pluto+ host/port and sample type
  string for live use, whether the receivers have one or two antennas each, the link he meant by
  "readsb-dsp" (we could not find a project by that name on 2026-12-10), and his own pipeline code.
- **Reused planning work.** The IQ revision of the old Phase 5 plan (PR #3 and the draft in the
  project files, `phase5-iq-draft/`) already researched the IQ formats, readsb, the Pluto+ and a
  working spike. Its findings are summarised in `.planning/research/PIPELINE.md`; its plan files
  were written against Group 10's globe and are superseded by Phases 2-4 here.

## Phase Details

### Phase 1: Contracts and Ingest
**Goal**: Every kind of decoded ADS-B data we might get turns into one common format with a manifest.
**In plain words**: Read the decoder's output (Beast, SBS, aircraft.json) into one tidy format. This is what the database loader builds on.
**Depends on**: Nothing
**Requirements**: DATA-01, DATA-02, DATA-03
**Status**: Complete (PR #2, merged 2026-12-10). Its detector plugin and verdict contract (PLUG-01, PLUG-02) moved to `SpoofingTestSuite/` on 2026-12-10; the plan files in `phases/01-contracts-and-ingest/` are kept as written.
**Plans**: 4 plans
- [x] 01-01-PLAN.md — Package skeleton, layer rules, CI
- [x] 01-02-PLAN.md — Canonical observation, recording manifest, deterministic JSONL I/O, JSON Schemas
- [x] 01-03-PLAN.md — Converters for test.txt, Beast and SBS captures; `adsbt convert`; fixtures
- [x] 01-04-PLAN.md — Detector contract and mock verdicts (now in `SpoofingTestSuite/`)

### Phase 2: IQ Replay Source
**Goal**: A recorded IQ file can be played into the pipeline exactly as a live SDR would deliver it, and a live Pluto+ can take its place by changing config.
**In plain words**: Build the "mock radio": play the professor's recording back at real speed so everything after it behaves as if the radio were live.
**Depends on**: Phase 1 (manifest conventions)
**Requirements**: IQ-01, IQ-02, IQ-03, IQ-04, IQ-05
**Success Criteria** (what must be TRUE):
  1. `adsbt iq replay FILE --speed 1` streams the file to stdout, a FIFO or a TCP port at its sample rate, and over a 60 s test the samples sent stay within 1% of the target rate; `--speed 4` runs four times faster.
  2. A client connecting to `adsbt iq serve` receives the same bytes as the file, from the moment it connects, like a networked radio.
  3. `adsbt iq inspect FILE` reports format, rate, centre frequency, duration and level, and `adsbt iq convert` turns the common formats into the decoder's input format with a manifest (source, sha256, format, rate, frequency).
  4. A synthetic IQ file of known messages (`adsbt iq synth`) exists and is used by the tests.
  5. A config file chooses the source (`file`, `tcp`, or `pluto`), and the live Pluto+ path is written and unit-tested against a fake server; the real-hardware check waits for the professor's connection details.
**Status**: Implemented 2026-12-10 (live Pluto+ hardware check and MATLAB files wait for the professor)
**Plans**: 1 plan
- [x] 02-01-PLAN.md — IQ source package, `adsbt iq` commands, tests, docs
**Research**: `.planning/research/PIPELINE.md` sections 1-3

### Phase 3: Decoder and Stream Splitting
**Goal**: An off-the-shelf decoder turns the IQ stream into aircraft messages, and the raw IQ is saved to disk at the same time without slowing the decoder.
**In plain words**: Plug in readsb to turn radio samples into messages, and keep a copy of the raw samples while it runs.
**Depends on**: Phase 2
**Requirements**: DEC-01, DEC-02, DEC-03, DEC-04, SPLIT-01, SPLIT-02, SPLIT-03
**Success Criteria** (what must be TRUE):
  1. A script builds readsb from a pinned commit (the same script runs in CI), and `adsbt pipeline up` starts replay → readsb with Beast on 30005, SBS on 30003 and aircraft.json in a known folder.
  2. In CI, synthetic IQ goes through readsb and every expected message comes out on the Beast port (read by Phase 1's `BeastReader`).
  3. With splitting on, raw IQ is written to disk through `mbuffer` while readsb decodes; throttling the disk on purpose does not drop decoder input, and the saved file replays to the same messages.
  4. Switching the decoder to dump1090-fa is a config change, and the docs say how to install it.
  5. (Optional) Two decoders on the same IQ feed a readsb in network-only mode, which merges them into one Beast stream.
**Plans**: 03-01 (complete, 2026-12-11; `.planning/phases/03-decoder-and-stream-splitting/`)
**Research**: `.planning/research/PIPELINE.md` sections 3-5

### Phase 4: Live Globe (Group 5)
**Goal**: The user watches aircraft decoded from IQ appear and move on Group 5's 3D globe in real time, from a replayed file now and from a live Pluto+ later.
**In plain words**: Replace Group 5's random planes with the real decoded aircraft. When this phase ends, the professor's first goal is met.
**Depends on**: Phase 3; Matthew's machine for the one-time copy of Group 5's code
**Requirements**: VIZ-01, VIZ-02, VIZ-03, VIZ-04, VIZ-05
**Success Criteria** (what must be TRUE):
  1. `web/` contains Group 5's app with a CREDITS.md entry naming Kaan Yigit, Jonathan Wang, Maison Wu and Bartu Koksal, a header on every copied or derived file, and a model license table; models we may not redistribute are not committed.
  2. With the pipeline running on the professor's recording, the globe shows its aircraft within about 2 s of the decoder seeing them, updating once a second, with 3D models chosen from the aircraft type.
  3. The collision panel shows correct units, and the fixes are listed in `web/README.md`.
  4. The page works without a Cesium Ion token (offline imagery), and a headless browser test in CI loads it, receives aircraft from a fixture aircraft.json, and checks they appear.
**Plans**: 04-01 (complete, 2026-12-11; `.planning/phases/04-live-globe/`)
**UI hint**: yes
**Research**: `.planning/research/PIPELINE.md` section 6

### Phase 5: Normalized Database
**Goal**: Decoded ADS-B data from any receiver, antenna and decoder is stored in a normalized PostgreSQL schema that can be queried and grows cleanly.
**In plain words**: Design the database and fill it from recordings. Each thing (a receiver, an antenna, an aircraft, a callsign) is stored once, and the millions of messages point at it.
**Depends on**: Phase 1 (can run in parallel with Phases 2-4)
**Requirements**: DB-01, DB-02, DB-03, DB-04, DB-06, DB-07
**Success Criteria** (what must be TRUE):
  1. Migrations create the schema in an empty PostgreSQL database, and `docs/database.md` shows a diagram and explains every table in plain words.
  2. `adsbt db load RECORDING` (canonical recording) and `adsbt db load --beast CAPTURE` fill the database; loading the same input twice adds nothing.
  3. A test loads the same frames as heard by two antennas and finds one message row with two reception rows.
  4. The example queries in `docs/database.md` run in tests on a small fixture and return the expected answers.
  5. CI runs the database tests against a real PostgreSQL server.
**Plans**: TBD
**Research**: `.planning/research/PIPELINE.md` section 7; schema design is the main open decision (sign-off by Matthew before the migration is frozen)

### Phase 6: Live Database Writer and 24/7 Operation
**Goal**: While the globe shows live traffic, every decoded message is also written to the database, continuously, from several receivers, with nothing lost across restarts.
**In plain words**: Turn on recording-to-database during live display and make it safe to leave running all day.
**Depends on**: Phase 3 (live decoder output) and Phase 5 (schema and loader)
**Requirements**: DB-05, OPS-01, OPS-02, OPS-03, OPS-04
**Success Criteria** (what must be TRUE):
  1. With the pipeline running, the globe and `adsbt db write --beast HOST:30005` run at the same time; stopping the database for a minute does not affect the globe, and the writer catches up afterwards from its buffer (or records the gap).
  2. Killing and restarting the writer or readsb leaves no duplicates and a recorded gap at most as long as the outage.
  3. Two receivers (two replayed files under different receiver ids) write into one database at once and their data stays separate and comparable.
  4. Message tables are partitioned by day and a retention setting removes old partitions in a test.
  5. A status command or page shows messages per second per receiver, decoder up/down, database lag and dropped samples.
  6. A soak test runs the replayed recording in a loop for at least an hour without memory growth or errors.
**Plans**: TBD

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Contracts and Ingest | 4/4 | Complete | 2026-12-10 |
| 2. IQ Replay Source | 1/1 | Complete | 2026-12-10 |
| 3. Decoder and Stream Splitting | 1/1 | Complete | 2026-12-11 |
| 4. Live Globe (Group 5) | 1/1 | Implemented (PR review) | 2026-12-11 |
| 5. Normalized Database | 0/TBD | Not started | - |
| 6. Live Database Writer and 24/7 Operation | 0/TBD | Not started | - |

Parked (not in this roadmap): the spoofing test suite, whose Phase 2 (spoof injection and answer
key) was completed on 2026-12-10 and lives in `SpoofingTestSuite/`.
