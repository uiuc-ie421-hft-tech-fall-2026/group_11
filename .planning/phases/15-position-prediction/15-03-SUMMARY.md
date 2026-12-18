---
phase: 15-position-prediction
plan: 03
status: complete
completed: 2026-12-18
---

# Plan 15-03 Summary

`intent` is the best method at every horizon on the O'Hare recording: 103 m median error 60 s
ahead (dead reckoning 118 m), 878 m in turns (1370 m), and 130 ft altitude error 120 s ahead
(297 ft). Table and explanation: `docs/prediction.md`.

All 153 airborne aircraft in the 15 minutes send target states; all selected altitudes come from
the autopilot panel (MCP/FCU), and about two thirds of the aircraft also send a selected heading.

## Each part, chosen on odd addresses, checked on even ones

| 60 s ahead | dead_reckoning | turn_decay | + altitude | + heading | + speed (10 s) | intent (all) |
|---|---:|---:|---:|---:|---:|---:|
| odd, all: median / 95 % (m) | 152 / 1549 | 152 / 1382 | 152 / 1382 | 152 / 1351 | 128 / 1351 | - |
| odd, altitude (ft) | 107 | 107 | 74 | 107 | 107 | - |
| even, all: median / 95 % (m) | 89 / 1508 | 89 / 1486 | 89 / 1486 | 89 / 1423 | 85 / 1442 | 85 / 1401 |
| even, turning median (m), 24 cases | 1641 | 1183 | 1183 | 1172 | 1175 | 1097 |
| even, altitude (ft) | 66 | 66 | 52 | 66 | 66 | 52 |

Each part alone was compared with `turn_decay`. Speed fade times of 10, 30, 60 s and no fade were
tried on the odd half; 10 s had the lowest median 60 s ahead (no fade was worse than none at all).

## Decisions

- The altimeter setting is decoded from the stored raw message rather than added to the schema
  now: it is the only missing field, and it keeps this plan out of the database layer. Storing it
  is listed under Next in `docs/prediction.md`.
- Selected altitudes rounded to 100 ft (sent in 32 ft steps); converted to pressure altitude with
  the ICAO standard atmosphere and the broadcast altimeter setting.
- A selected heading only ends a turn already going on: the mode bits (heading select or LNAV)
  are not sent by these aircraft, so a heading alone says nothing about what the aircraft will do.

## Found on the way

- In turns, the altitude part makes the altitude error worse in both halves (even: 160 to 258 ft at
  60 s). The cases are departures cleared higher before levelling off and approaches descending
  below the panel altitude on the glide slope. Not fixed: a rule for "near the airport" would be
  tuned on the data it is scored on.
