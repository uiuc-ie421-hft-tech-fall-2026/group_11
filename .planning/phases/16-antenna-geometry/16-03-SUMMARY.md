---
phase: 16-antenna-geometry
plan: 03
requirements: [GEO-03]
completed: 2026-12-19
---

# Plan 16-03 summary: clock sync across receivers (Jatin's sim-clocks)

Built by Jatin Hyanki on the `sim-clocks` branch, merged into `feat/antenna-geometry`:

- `drift/align.py`: a second receiver's start offset and sample-clock rate from messages both
  heard (least squares, far-off pairs dropped); each message is then cut at its fitted place.
  `docs/clock-sync.md` states the assumptions (shared 10 MHz reference, clocks within 100 ppm).
- `drift/offsets.py`: each antenna's own time and phase offset from parked aircraft, given the
  antenna positions (`docs/offset-solver.md`).
- Tests for 2 to 8 antennas on several receivers (`docs/multi-receiver-tests.md`).

How it joins Phase 16: `adsbt geometry fit` now prints the fitted antenna positions in the
format the offset solver needs, and `geometry/frame.py` uses Jatin's WGS84 conversions
(`drift/geometry.py`, exact inverse) instead of its own. The fit gives the same answer with them.

Not done: real data, until a second receiver exists.
