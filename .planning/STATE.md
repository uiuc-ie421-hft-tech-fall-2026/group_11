---
gsd_state_version: '1.0'
status: planning
progress:
  total_phases: 6
  completed_phases: 1
  total_plans: 4
  completed_plans: 4
  percent: 17
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-10)

**Core value:** Raw radio samples from a file or a live SDR become aircraft on the 3D globe in real time, and the same decoded messages land in a normalized database that can run 24/7 across several antennas and receivers.
**Current focus:** Phase 2 - IQ Replay Source (not yet planned)

## Current Position

Phase: 1 of 6 complete; next Phase 2 (IQ replay source)
Plan: none yet for Phase 2
Status: Roadmap rewritten for the IQ pipeline and database refocus; awaiting Matthew's review
Last activity: 2026-12-10 — Plans rewritten around IQ source → decoder → Group 5 globe → database (Matthew's directive, following the professor's priorities). All spoofing code, configs, docs, fixtures and plans moved to `SpoofingTestSuite/` with its own package (`spoof_suite`, CLI `spoofsuite`) and CI job. Old roadmap (6 phases, spoofing test suite; Phases 1-2 done) is archived at `SpoofingTestSuite/planning/`.

Progress: [██░░░░░░░░] 17%

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table. Recent ones:

- [Refocus, 2026-12-10]: Pipeline is IQ mock stream (file replay now, TCP later) → off-the-shelf decoder → globe, then the decoder output also writes to a database in parallel. The database layer is the focus; spoofing is parked in `SpoofingTestSuite/`.
- [Refocus]: Target globe is Group 5's Spring 2025 app, not Group 10's. Matthew approved copying it into the repo with credit (2026-12-10).
- [Refocus]: Phase 1 code (canonical format, Beast/SBS/aircraft.json converters) stays in the core package because the database loader builds on it. Its detector contract and mock verdicts moved to `SpoofingTestSuite/`.
- [Roadmap]: Stream splitting sits in Phase 3 with the decoder (small, and needs the decoder to test). Database gets two phases (schema + batch load; live writer + 24/7).

### Pending Todos

- Ask the professor: IQ file format, rate, centre frequency and how to transfer it (~7.5 GB); Pluto+ host, port and sample type; antennas per receiver; link for "readsb-dsp"; his pipeline code.
- Copy Group 5's code from Matthew's Mac (`~/Downloads/group-05-adsb-before-us`) into `web/` at the start of Phase 4, and check each `.glb` model's license first.
- Matthew to sign off on PostgreSQL and on the frame/reception design before Phase 5 freezes the schema.
- PR #3 (old Phase 5 plan built on Group 10's globe) is superseded by this roadmap; close it once Matthew agrees.
- Consider renaming the core package `adsb_trust` (a spoofing-era name) to something like `adsb_pipeline`; not done yet to keep this change reviewable.

### Blockers/Concerns

- No real IQ in hand yet; development uses synthetic IQ (known answers) until the professor's file arrives.
- Live Pluto+ details unknown; the live path can only be tested against a fake server for now.
- Some of Group 5's 3D models may not be redistributable.

## Session Continuity

Last session: 2026-12-10
Stopped at: Roadmap rewritten; PR open for Matthew's review
Resume file: None (next: discuss and plan Phase 2)
