---
gsd_state_version: '1.0'
status: planning
progress:
  total_phases: 6
  completed_phases: 4
  total_plans: 7
  completed_plans: 7
  percent: 67
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-10)

**Core value:** Raw radio samples from a file or a live SDR become aircraft on the 3D globe in real time, and the same decoded messages land in a normalized database that can run 24/7 across several antennas and receivers.
**Current focus:** Phase 5 - Normalized Database (Phase 4 in PR review)

## Current Position

Phase: 4 of 6 implemented (PR review); next Phase 5 (normalized PostgreSQL database)
Plan: 04-01 complete
Status: Group 5's globe (web/) reads readsb's aircraft.json every second; `adsbt iq synth --traffic` makes six moving made-up aircraft for demos and tests; browser tests run in CI.
Last activity: 2026-12-11 — Phase 4 implemented (PR, on top of PR 9's copy of Group 5's code). Matthew asked to keep all of Group 5's 3D models. Phase 3 (PR #8) merged.

Progress: [███████░░░] 67%

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table. Recent ones:

- [Refocus, 2026-12-10]: Pipeline is IQ mock stream (file replay now, TCP later) → off-the-shelf decoder → globe, then the decoder output also writes to a database in parallel. The database layer is the focus; spoofing is parked in `SpoofingTestSuite/`.
- [Refocus]: Target globe is Group 5's Spring 2025 app, not Group 10's. Matthew approved copying it into the repo with credit (2026-12-10).
- [Refocus]: Phase 1 code (canonical format, Beast/SBS/aircraft.json converters) stays in the core package because the database loader builds on it. Its detector contract and mock verdicts moved to `SpoofingTestSuite/`.
- [Matthew, 2026-12-10]: PostgreSQL approved; each transmitted frame stored once with one reception row per antenna/receiver (for comparing signal strength between receivers). Spoofing suite removed from CI (run by hand).
- [Phase 2]: IQ formats follow readsb; IQ recording = folder with samples.<fmt> + manifest.json; live Pluto+ via iio_attr/iio_readdev (untested on hardware). See phases/02-iq-replay-source/02-CONTEXT.md.
- [Phase 3]: Decoders run as separate programs joined by pipes/FIFOs; ports bound to 127.0.0.1 by default; two mbuffers (split + record) so a slow disk cannot stall the decoder; merged Beast keeps both copies (database de-duplicates). See phases/03-decoder-and-stream-splitting/03-CONTEXT.md.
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

Last session: 2026-12-11
Stopped at: Phase 4 implemented; PR open for Matthew's review
Resume file: None (next: Phase 5, database schema; needs Matthew's sign-off before the migration is frozen)
