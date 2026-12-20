---
phase: 15-position-prediction
plan: 04
status: complete
completed: 2026-12-18
---

# Plan 15-04 Summary

Clicking an aircraft now also shows where it is predicted to fly: an orange dashed line for the
next 2 minutes with points at +30, +60 and +120 s, and a "Prediction" section in the panel
(positions and altitudes at 60 and 120 s with their typical error, the autopilot's selected
altitude and heading). `GET /api/predict/{icao}` answers in under 0.1 s on the O'Hare recording.

## Decisions

- `intent` only (the best scored method); the typical errors shown are its medians from the
  scored run, at the scored horizons only.
- The path starts from the newest stored position, not the live one: on a live feed they are
  1-2 s apart. (On the soak data the database stopped 2.5 minutes before the decoders, so there
  the line starts behind the aircraft.)
- No prediction when the newest position is over 5 s old or there is no speed from the last 10 s,
  with the reason in the panel; the rest of the panel works without the prediction endpoint.
- Group 5's collision cones are unchanged.

## Found on the way

- Selected heading 0: the first real-data path turned an American Airlines A321 flying 202
  degrees round to north. Nine aircraft send only 0 (with the "valid" bit set) while flying
  42-270 degrees, and this one switched from 180 to 0 and flew on at 173 degrees for 17 minutes.
  Others send 0 when really flying north. An exact 0 is now ignored; on the scored run that
  changes only the 95th percentile (60 s ahead: 1368 to 1375 m overall, 3404 to 4225 m in the
  39 turning cases), not the medians. Ignoring 0 only until another heading was sent was tried
  and rejected: this aircraft had sent 180 before.
