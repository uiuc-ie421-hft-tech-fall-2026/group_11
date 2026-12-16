---
phase: 07-surface-positions
plan: 01
status: complete
completed: 2026-12-15
---

# Plan 07-01 Summary

Surface positions decode to the textbook answer (Sun, 52.32061 N 4.73473 E), and encoded stopped
aircraft round-trip at Chicago, Sydney and next to the equator/date line.

## Decisions

- No reference point, no position: surface CPR repeats every 90 degrees, so a guess could be on
  another continent.
- Pair window 50 s at 25 kt or less, otherwise 25 s, as dump1090-fa does.
- Type codes 5-8 change from `kind: other` to `position`. The format version stays 1: no field
  was added and `on_ground` already existed.
