---
phase: 15-position-prediction
plan: 01
status: complete
completed: 2026-12-18
---

# Plan 15-01 Summary

`adsbt predict eval` scores predictors on stored tracks: `docs/prediction.md`. 15 minutes of the
O'Hare recording (203 aircraft, 12,360 cases) take about 2 s. Dead reckoning: 9 m median error
10 s ahead, 118 m at 60 s, 341 m at 120 s; standing still: 1.7, 10 and 20 km.

## Decisions

- Positions and velocities are read separately. The API's track matches each position with the
  nearest velocity within 5 s either way, which would let a predictor see the future.
- Methods answer for all anchors of a segment at once (a Kalman filter runs forward through the
  track) instead of being called once per anchor; a property test cuts each track at the anchor
  and checks that no answer changes.
- Methods are compared on the same cases only (truth known, every method answered).
- The local frame uses the radii at the middle latitude (mid-latitude sailing), so a constant
  track is a straight line in it (3 mm off over a 15 km diagonal near O'Hare; a fixed-latitude
  frame was 8 m off).
- Flight phase from the past only; errors split along and across the track.

## Found on the way

- Most of what dead reckoning misses is along the track (85 of 118 m at 60 s), not across.
