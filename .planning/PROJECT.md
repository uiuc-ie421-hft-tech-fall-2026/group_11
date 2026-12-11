# group-11-adsb-pipeline

## What This Is

A live ADS-B pipeline built by UIUC Group 11 (IE 421). It takes raw radio samples (IQ) from a
software-defined radio, turns them into aircraft messages with an off-the-shelf decoder, shows
the aircraft on a 3D globe in real time, and writes every decoded message into a normalized SQL
database at the same time, so the data can be kept 24/7 from several antennas and receivers and
analysed later.

```
                                         ┌──► globe (Group 5's Cesium app, real time)
 IQ source ──► (split) ──► decoder ──────┤
 file replay     │        (readsb)       └──► database writer ──► PostgreSQL (normalized)
 or TCP from     └──► raw IQ to disk
 the Pluto+ SDR
```

The order of work follows the professor's priorities (2026-12-10): first get IQ through a decoder
onto the globe in real time, then split the streams, then the database. The database layer is the
main contribution. Spoofing detection was the original focus and is parked in
`SpoofingTestSuite/` for later (see "Parked work").

## How It Works, in Plain Words

ADS-B is the radio message every airliner broadcasts about itself: "I am aircraft A1B2C3, I'm
here, at this altitude, going this fast." The professor's Pluto+ radios sit on the network and
send the raw radio signal around 1090 MHz as a stream of number pairs called IQ samples (about
2.4 million pairs per second). IQ is not readable yet; a **decoder** program finds the message
pulses in it and turns them into messages.

1. **IQ source.** For now we play back a recorded IQ file at its real speed (or faster), so it
   looks exactly like a live radio. Later the same pipeline reads IQ over TCP from a real Pluto+.
   Swapping one for the other is a config change.
2. **Split.** Standard Linux tools (pipes, FIFOs, `tee`, `mbuffer`) copy the IQ stream so one copy
   goes to disk (to keep the raw signal) and one or two copies go to decoders.
3. **Decoder.** An existing open-source decoder (readsb first; dump1090-fa as the alternative). We
   do not write our own decoder: that is Group 9's project.
4. **Globe.** Group 5's Spring 2025 3D Cesium globe shows the decoded aircraft in real time.
5. **Database.** In parallel with the globe, a writer stores every decoded message in PostgreSQL.
   "Normalized" means each fact is stored once in its own table and referenced by key: a
   receiver, an antenna, an aircraft, a callsign, a decoder version are each one row, and the
   millions of messages point at them. That keeps the database small and consistent when it runs
   all day with many antennas.

## Core Value

Raw radio samples from a file or a live SDR become aircraft on the 3D globe in real time, and the
same decoded messages land in a normalized database that can run 24/7 across several antennas and
receivers.

## Requirements

### Validated

- ✓ Canonical per-message recording format (obs.jsonl + manifest) with converters for Beast and
  SBS captures (the decoder's own output formats) and aircraft.json snapshots — Phase 1
- ✓ Beast and SBS framers with property tests (`backend/src/adsb_trust/wire/`) — Phase 1
- ✓ IQ source: replay at the sample rate (or N×) to stdout/FIFO/TCP, TCP IQ server and client,
  inspect/convert with manifests, synthetic known-answer IQ that readsb fully decodes — Phase 2
- ✓ Decoder and splitting: `adsbt pipeline` runs IQ source → readsb (or dump1090-fa, or both
  merged) with raw IQ saved through a split and a record mbuffer; pinned decoder builds in CI;
  aircraft database gives types — Phase 3
- ✓ Live globe: Group 5's app in `web/` reads readsb's aircraft.json every second, runs without a
  Cesium token, known bugs fixed; `adsbt iq synth --traffic` gives moving test aircraft — Phase 4

### Active

**Waiting on the professor (built, not yet checked on real input)**
- [ ] Read IQ live from a Pluto+ over the network (written and unit-tested; needs his host, port
  and sample type)
- [ ] Convert MATLAB IQ files, if that is the format of his recording
- [ ] Run his 13-minute recording through the pipeline onto the globe

**Database**
- [ ] Normalized PostgreSQL schema for receivers, antennas, decoders, sessions, aircraft and messages
- [ ] Batch loader for recordings, and a live writer that runs alongside the globe without slowing it
- [ ] Runs 24/7: reconnects, survives restarts, handles several receivers and antennas, partitions by time

### Out of Scope

- Writing our own decoder or demodulator — Group 9's work; we use readsb / dump1090-fa
- Low-latency C++ decoding, latency benchmarks, camera fusion, FPGA — Group 9's work
- RF transmission of anything — receive only
- Spoofing detection, spoof injection and detector comparison — parked in `SpoofingTestSuite/`,
  to come back after the database (it can then run on stored data)
- Fixing Group 10's Julia backend or extending Group 10's globe — the target globe is Group 5's
- Owning or operating the SDR hardware — the professor's Pluto+ radios stream to us

## Context

- **Professor's direction (2026-12-10).** Pluto+ SDRs (Zynq FPGA + ARM Linux) sit on the network
  and stream raw IQ to whoever asks. First goal: replay his recorded IQ (13 minutes from a Pluto+
  near Willis Tower) in real time, demodulate it with off-the-shelf decoders (dump1090-fa, readsb,
  readsb-dsp), and show it on Group 5's Spring 2025 globe; file replay and live SDR should be
  equivalent. Then split streams with pipes/FIFOs/mbuffer. Then a normalized SQL database for 24/7,
  multi-antenna, multi-receiver use. Analysis (for example, bad old avionics vs spoofing) comes after.
  He will send his own pipeline code later.
- **Target globe: Group 5** (IE 421 Spring 2025, "Real-time ADS-B Tracking and Collision Warning
  System": Kaan Yigit, Jonathan Wang, Maison Wu, Bartu Koksal). A plain CesiumJS page served by
  Express (`npm ci`, `node server.js`, port 8001), no build step, needs a Cesium Ion token. It has no
  live data: 50 planes are generated in the browser. Its records already use dump1090 aircraft.json
  field names (`hex`, `lat`, `lon`, `alt_baro`, `gs`, `track`), and it picks 3D models by aircraft
  type. The folder has no license file and some `.glb` models come from the Fab marketplace with
  their own licenses. It is now in `web/` (PR #9, copied from Matthew's Mac with credit), with all
  models kept at Matthew's request (2026-12-11) and their origins in `web/MODELS.md`. Phase 4 fed
  it from readsb and fixed its display bugs; the changes are listed in `web/README.md`.
- **Group 10's Hesperus** (MIT): only its `test.txt` is kept, in `fixtures/hesperus/` with its
  license; the rest of the project was removed on 2026-12-11 (Matthew). `test.txt` is our only real decoded sample and is used by Phase 1's converter tests.
- **What Phase 1 already gives the database:** readsb's Beast output (port 30005) carries every
  frame with a signal level and a 12 MHz timestamp; `wire/beast.py` parses it and `ingest/beast.py`
  decodes it with pyModeS into canonical observations. That is the front half of the DB writer.
- Research for the new phases: `.planning/research/PIPELINE.md`.

## Parked work

`SpoofingTestSuite/` holds everything from the spoofing focus, unchanged in behaviour and still
with its tests passing (run by hand; removed from CI on 2026-12-10 at Matthew's request): the traffic simulator, five cited spoof attacks with an answer key, scenario suites,
the leakage probe, the detector plugin and verdict contract, the mock verdict stream, and the old
plan (`SpoofingTestSuite/planning/`). Its own README says how to run it.

## Constraints

- **Decoder**: off-the-shelf only (readsb, dump1090-fa); Group 9 builds decoders
- **Data source**: replayed IQ files until live Pluto+ details (host, port, sample format) arrive
- **Legal/safety**: receive only, no RF transmission
- **Scope**: must not overlap Group 9 (decoder, latency, camera fusion, FPGA)
- **Frontend**: Group 5's globe, extended rather than rewritten
- **Language**: Python for our code (decision from Matthew); decoders are external C programs
- **Attribution**: cite everything; credit previous groups (Group 5, Group 10) by name in
  `CREDITS.md` and where their work is used (`.planning/CONVENTIONS.md`)

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Refocus on IQ → decoder → globe → database; park spoofing in `SpoofingTestSuite/` | Matthew, 2026-12-10, following the professor's priorities | ✓ Adopted (this revision) |
| Target globe is Group 5's, copied into `web/` with credit | Professor's target UI; Matthew approved copying with credit (2026-12-10) | ✓ Done (PR #9, fed live in Phase 4) |
| Keep all of Group 5's 3D models, including Fab-marketplace and unknown-origin ones | Matthew, 2026-12-11; the repository is private. Origins in `web/MODELS.md`; a missing model falls back to a point | ✓ Adopted (check before going public) |
| Remove Group 10's Hesperus project, keeping only `test.txt` with its MIT license | Matthew, 2026-12-11; Group 5's globe replaced it | ✓ Done (PR #10) |
| Remove the spoofing suite from CI (tests run by hand) | Matthew, 2026-12-10 | ✓ Done (PR #7) |
| readsb (wiedehopf fork, pinned commit) as the first decoder, dump1090-fa as the alternative | Reads IQ from stdin in the Pluto sample format, has a Pluto driver, writes aircraft.json with aircraft types; decoded every synthetic burst (dump1090-fa about 90%) | ✓ Done (Phase 3, commits 5a43f40 and 465e063) |
| Two mbuffers (split + record) instead of one | One mbuffer with two outputs writes them in step, so a slow disk stalled the decoder (measured) | ✓ Done (Phase 3) |
| Globe polls readsb's aircraft.json once a second (no WebSocket relay) | Simplest feed; readsb already merges and ages aircraft | ✓ Done (Phase 4) |
| PostgreSQL as the database, each frame stored once with one reception row per antenna/receiver | Normalized SQL with real concurrency for 24/7 multi-receiver writes; lets us compare signal strength between receivers on the same message | ✓ Approved by Matthew (2026-12-10) |
| DB writer reads readsb's Beast port, separately from the globe | readsb serves several clients at once, so display and storage run in parallel with no custom fan-out | — Pending (Phase 6) |
| Keep Phase 1 code (canonical format, Beast/SBS converters) | It is the front half of the DB loader | ✓ Adopted |
| Cite everything, especially work from previous groups | Matthew, 2026-12-10 | ✓ Adopted (CREDITS.md, CONVENTIONS.md) |

## Evolution

This document evolves at phase transitions and milestone boundaries (`/gsd-transition`,
`/gsd-complete-milestone`): move validated requirements up, add new ones, log decisions, and check
that "What This Is" still holds.

---
*Last updated: 2026-12-11 after Phases 2-4 were completed and merged*
