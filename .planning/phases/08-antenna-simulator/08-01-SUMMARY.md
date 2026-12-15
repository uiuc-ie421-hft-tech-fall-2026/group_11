---
phase: 08-antenna-simulator
plan: 01
status: complete
completed: 2026-12-15
---

# Plan 08-01 Summary

`adsbt calib sim` writes one Beast capture per antenna. Arrival-time differences match the geometry
and clocks to about one 12 MHz tick, and the same seed gives identical bytes.

## Decisions

- Messages, not IQ: the question is geometry and clocks. readsb's timing error on IQ is measured
  in Phase 10.
- Two scenarios: `airport` (antennas around O'Hare) and `downtown` (near Willis Tower, gates at
  O'Hare and Midway), because the geometry differs so much.
- Best case by design: no reflections, no terrain, loss does not depend on distance.
- Noise and clock sizes are our own choices, not measurements.

## Noted, not changed

pyModeS gives no parity verdict for DF11, so `convert beast` marks every DF11 `crc_ok: false`.
