---
gsd_state_version: '1.0'
status: planning
progress:
  total_phases: 6
  completed_phases: 2
  total_plans: 5
  completed_plans: 5
  percent: 33
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-10)

**Core value:** Raw radio samples from a file or a live SDR become aircraft on the 3D globe in real time, and the same decoded messages land in a normalized database that can run 24/7 across several antennas and receivers.
**Current focus:** Phase 3 - Decoder and Stream Splitting (Phase 2 in PR review)

## Current Position

Phase: 2 of 6 implemented (PR review); next Phase 3 (decoder and stream splitting)
Plan: 02-01 complete
Status: Phase 2 implemented: `adsbt iq` synth/inspect/convert/replay/serve/read/source; readsb decodes every synthetic burst via pipe, FIFO and TCP; 60 s replay in 60.28 s
Last activity: 2026-12-10 — Phase 2 implemented (PR). Matthew approved PostgreSQL and the store-once frame + per-antenna reception design, and asked to drop the spoofing CI job (done). Before that: Plans rewritten around IQ source → decoder → Group 5 globe → database (Matthew's directive, following the professor's priorities). All spoofing code, configs, docs, fixtures and plans moved to `SpoofingTestSuite/` with its own package (`spoof_suite`, CLI `spoofsuite`) and CI job. Old roadmap (6 phases, spoofing test suite; Phases 1-2 done) is archived at `SpoofingTestSuite/planning/`.

Progress: [███░░░░░░░] 33%

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table. Recent ones:

- [Refocus, 2026-12-10]: Pipeline is IQ mock stream (file replay now, TCP later) → off-the-shelf decoder → globe, then the decoder output also writes to a database in parallel. The database layer is the focus; spoofing is parked in `SpoofingTestSuite/`.
- [Refocus]: Target globe is Group 5's Spring 2025 app, not Group 10's. Matthew approved copying it into the repo with credit (2026-12-10).
- [Refocus]: Phase 1 code (canonical format, Beast/SBS/aircraft.json converters) stays in the core package because the database loader builds on it. Its detector contract and mock verdicts moved to `SpoofingTestSuite/`.
- [Matthew, 2026-12-10]: PostgreSQL approved; each transmitted frame stored once with one reception row per antenna/receiver (for comparing signal strength between receivers). Spoofing suite removed from CI (run by hand).
- [Phase 2]: IQ formats follow readsb; IQ recording = folder with samples.<fmt> + manifest.json; live Pluto+ via iio_attr/iio_readdev (untested on hardware). See phases/02-iq-replay-source/02-CONTEXT.md.
- [Roadmap]: Stream splitting sits in Phase 3 with the decoder (small, and needs the decoder to test). Database gets two phases (schema + batch load; live writer + 24/7).

### Pending Todos

- Ask the professor: IQ file format, rate, centre frequency and how to transfer it (~7.5 GB); Pluto+ host, port and sample type; antennas per receiver; link for "readsb-dsp"; his pipeline code.
- Copy Group 5's code from Matthew's Mac (`~/Downloads/group-05-adsb-before-us`) into `web/` at the start of Phase 4, and check each `.glb` model's license first.
- Consider renaming the core package `adsb_trust` (a spoofing-era name) to something like `adsb_pipeline`; not done yet to keep this change reviewable.

### Blockers/Concerns

- No real IQ in hand yet; development uses synthetic IQ (known answers) until the professor's file arrives.
- Live Pluto+ details unknown; the live path can only be tested against a fake server for now.
- Some of Group 5's 3D models may not be redistributable.

## Session Continuity

Last session: 2026-12-10
Stopped at: Phase 2 implemented; PR open for Matthew's review
Resume file: None (next: Phase 3, decoder and stream splitting)
