---
phase: 15-position-prediction
plan: 02
status: complete
completed: 2026-12-18
---

# Plan 15-02 Summary

Constant turn rate made things worse; a turn rate that fades out made them better. Results:
`docs/prediction.md`.

| 60 s ahead, median / 95 % (m) | dead_reckoning | turn_rate | turn_decay | kalman |
|---|---:|---:|---:|---:|
| all (2409 cases) | 118 / 1549 | 148 / 1984 | 118 / 1425 | 125 / 1594 |
| turning (41 cases) | 1370 / 5399 | 3487 / 5574 | 1029 / 4023 | 1438 / 5666 |

## Choosing the decay time

`turn_decay` has two settings. They were chosen on the 94 aircraft with an odd ICAO address
(decay 5, 10, 20, 30, 60 s; dead band 0, 0.5, 1 deg/s; lowest median at 60 s, then lowest 95th
percentile: 5 s and 0.5 deg/s) and checked on the 109 with an even address:

| Even addresses, 60 s ahead | dead_reckoning | turn_decay (5 s) | turn_decay (10 s) |
|---|---:|---:|---:|
| all, median / 95 % (m) | 89 / 1508 | 89 / 1486 | 90 / 1495 |
| turning, median / 95 % (m), 24 cases | 1641 / 5232 | 1183 / 4399 | 1660 / 3719 |

Both halves are from the same recording and only 15 minutes long; the turning numbers rest on a
few dozen cases.

## Decisions

- Constant turn rate kept in the table: it shows why the fading turn is needed (real turns end).
- Kalman filter per axis (east, north, up) in closed form; its frame moves with the aircraft every
  5 km. Noise values are starting points, not tuned. Its 95 % ellipse held 82-91 % overall and
  about 20 % in turns: it is too sure of itself. Tuning it, or an interacting multiple model
  (straight + turning), is left for later.

## Left

- Speed changes along the track (the biggest remaining error) and autopilot intent (15-03).
- API endpoint and the predicted path on the globe (15-04).
