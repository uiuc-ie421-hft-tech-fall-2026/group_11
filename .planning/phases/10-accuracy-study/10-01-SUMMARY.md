---
phase: 10-accuracy-study
plan: 01
status: complete
completed: 2026-12-16
---

# Plan 10-01 Summary

Results are in `report.md`. Base case: 86 m median horizontal error, simulated.

## Decisions

- Added a fixed timing error per aircraft and antenna (50 ns) to the simulator and solver, after
  measuring that readsb's delay depends on signal strength. Phase 9's smaller errors left it out.

## Open

- Correcting timestamps for signal strength is the most promising improvement; not done.
- No real captures yet.
