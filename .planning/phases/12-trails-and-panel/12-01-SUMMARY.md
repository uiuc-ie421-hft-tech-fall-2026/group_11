---
phase: 12-trails-and-panel
plan: 01
status: complete
completed: 2026-12-17
---

# Plan 12-01 Summary

Trails and the click panel work on the two-antenna recording: 97 trails for 101 aircraft, and the
panel for a clicked Southwest 737-700 shows its registration, operator, callsign and messages per
antenna. `web/README.md` lists the changes to Group 5's files.

## Decisions

- Trails only for aircraft on the globe now, polled every 5 s (once more 1.5 s after loading,
  when the first live snapshot has placed the aircraft).
- A trail is cut where two points are more than 60 s or 1200 kt apart: the replayed recording
  starts again every 19.5 minutes, and real data has the odd bad position.
- One click opens the panel; Group 5's double click (follow) is unchanged. Cesium's own info box,
  which was empty for these entities, is hidden.
- Everything that came over the air (callsigns above all) is shown with textContent: anyone with
  a transmitter could otherwise put HTML on our page. A test sends `<img onerror=...>`.
- No chart library: the altitude chart is a small SVG polyline.

## Left

- Trails are one colour; fading with age would need per-vertex colours (Cesium primitives).
- With software rendering (CI, headless) about 100 aircraft make the page slow to screenshot; on
  a laptop GPU it was not measured yet (STATE.md already lists this check).
