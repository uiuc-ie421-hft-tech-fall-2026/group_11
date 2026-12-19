---
gsd_state_version: '1.0'
status: planning
progress:
  total_phases: 10
  completed_phases: 5
  total_plans: 8
  completed_plans: 8
  percent: 50
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-11)

**Core value:** Raw radio samples from a file or a live SDR become aircraft on the 3D globe in real time, and the same decoded messages land in a normalized database that can run 24/7 across several antennas and receivers.
**Current focus:** Phase 16 (antenna geometry), plans 16-01 (every message measured with its aircraft's position) and 16-02 (antennas fitted: site about 600 m west of Willis Tower, not O'Hare; baseline 3.83 m) done. Plan 17-01 done (direction and strength checks; at 1% false alarms per check, 51-82% of fake aircraft caught within 120 s). 16-03 done by Jatin's clock sync (sim-clocks, merged into feat/antenna-geometry 2026-12-19; his drift/geometry.py conversions now also used by geometry/frame.py). Phases 16-18 planned 2026-12-19 (geometry, signal direction, spoofing detector). Phase 15 done on feat/position-prediction. Phase 6 soak test still to rerun before its PR; then PRs for Phases 6, 11-12 and 15.

## Current Position

Phase: 5 of 6 complete; Phase 6 in progress
Plan: 06-01 done (several antennas, hourly partitions, table per message type)
Status: IQ source → readsb → Group 5's globe works end to end on synthetic IQ, with raw IQ saved at the same time. Everything is merged to main (Phase 2 PR #7, Phase 3 PR #8, Group 5 copy PR #9, Group 10 removal PR #10, Phase 4 PR #11 / main f1f8084).
Last activity: 2026-12-19 — Phases 16-18 planned; plans 16-01, 16-02 and 17-01 done. 2026-12-18: Phase 15 complete.

Calibration track: Phases 7-10 added 2026-12-15 beside the database work (all four done, in PR review).

Progress: [█████░░░░░] 50%

## Accumulated Context

### Decisions

Decisions are logged in the PROJECT.md Key Decisions table. Recent ones:

- [Refocus, 2026-12-10]: Pipeline is IQ mock stream (file replay now, TCP later) → off-the-shelf decoder → globe, then the decoder output also writes to a database in parallel. The database layer is the focus; spoofing is parked in `SpoofingTestSuite/`.
- [Matthew, 2026-12-10]: PostgreSQL; each transmitted frame stored once with one reception row per antenna/receiver (to compare signal strength between receivers). Spoofing suite removed from CI (run by hand).
- [Matthew, 2026-12-11]: Group 10's Hesperus removed except `test.txt` (`fixtures/hesperus/`). All of Group 5's 3D models kept (private repo; check `web/MODELS.md` before going public).
- [Phase 2]: IQ formats follow readsb; IQ recording = folder with samples.<fmt> + manifest.json; live Pluto+ via iio_attr/iio_readdev (untested on hardware). See phases/02-iq-replay-source/02-CONTEXT.md.
- [Phase 3]: Decoders run as separate programs joined by pipes/FIFOs; ports bound to 127.0.0.1 by default; two mbuffers (split + record) so a slow disk cannot stall the decoder; merged Beast keeps both copies (database de-duplicates). See phases/03-decoder-and-stream-splitting/03-CONTEXT.md.
- [Matthew, 2026-12-16]: Calibration goal is a configurable drift detector that reports phase, gain and time drift between IQ streams (files now, live later, more antennas later). No correction of the stream for now. One PR per phase (7-10); database phases unchanged.
- [Phase 4]: Globe polls aircraft.json once a second and shows data time; synthetic moving aircraft use addresses DE0001-DE0006 (checked absent from the aircraft database). Group 5's head-on gap in `cpa()` flagged, not changed. See phases/04-live-globe/04-CONTEXT.md.

### Pending Todos

- Ask the professor: the recorded IQ file's format, sample rate, centre frequency and how to transfer it (~7.5 GB); Pluto+ host, port and sample type; antennas per receiver; which project "readsb-dsp" means; his pipeline code.
- Ask the professor whether the tables per message type (docs/database.md) are the split he wants, and where the database runs 24/7.
- Check by hand on a laptop GPU: the globe with about 1000 aircraft (headless CI renders in software).
- Consider renaming the core package `adsb_trust` (a spoofing-era name) to something like `adsb_pipeline`.

### Blockers/Concerns

- No real IQ in hand yet; everything so far is checked on synthetic IQ.
- Live Pluto+ details unknown; the live path is only tested against a fake server.
- Some of Group 5's 3D models (Fab marketplace, unknown origin) may not be redistributable; fine while the repository is private.

## Session Continuity

Last session: 2026-12-11
Stopped at: Phases 1-4 complete and merged; planning docs updated
Resume file: None (next: plan Phase 5 when Matthew asks)
