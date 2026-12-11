---
phase: 04-live-globe
plan: 01
status: complete
completed: 2026-12-11
---

# Plan 04-01 Summary

Group 5's globe now shows the decoder's aircraft, updating every second from readsb's
aircraft.json. Synthetic IQ with six moving aircraft goes through readsb onto the globe.

## Measured / checked (2026-12-11)

- Synthetic traffic, 4 s: all 6 aircraft in aircraft.json with callsign, speed within 1 kt,
  track within 0.5 degrees, position equal to a transmitted one within the CPR grid.
- Headless Chromium (software WebGL), no Ion token: fixture with 6 records shows the 4 that can
  be placed; a removed aircraft disappears at the next poll; a crossing pair 4.5 NM apart shows
  "CPA in about 32 s at 0.0x NM" (Group 5's code missed this pair: different grid cells).
- Core tests: 180 passed, 99% coverage.

## Requirement status

| Req | Status |
|-----|--------|
| VIZ-01 copy with credit and model license table | Done (PR #9 copy; all models kept at Matthew's request, 2026-12-11; licenses listed in web/MODELS.md) |
| VIZ-02 live aircraft, about once a second, data time | Done |
| VIZ-03 replay shows the same aircraft at the same pace | Done for synthetic IQ (real recording still to come) |
| VIZ-04 known display bugs fixed and listed | Done, plus two more found (grid cells, unknown types) |
| VIZ-05 runs without an Ion token | Done |

## Open

- The 1000-aircraft, smooth-frame-rate check needs a real GPU (by hand on a laptop).
- Head-on pairs are never warned about (Group 5's method); left for the collision-logic owner.
