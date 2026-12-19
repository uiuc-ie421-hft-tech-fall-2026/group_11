---
phase: 16-antenna-geometry
plan: 02
requirements: [GEO-02]
completed: 2026-12-19
---

# Plan 16-02 summary: the antennas fitted from aircraft

## Built

- `geometry/fit.py`: robust fit of the baseline (3 axes) and cable offset, optionally the site
  (east, north). Cosine cost (weighted least squares for small errors, bounded per message),
  coherence weights, closed-form offset, grid over horizontal places in height layers to find the
  peaks, Newton refinement, sandwich standard errors, runner-up peak reported.
- `adsbt geometry fit MEASURED --site LAT,LON[,H] [--fit-site] [--out fit.json]`, with a check
  on held-out aircraft (fit on odd addresses, scored on even ones).
- `frame.moved` (small offsets to latitude and longitude). Docs: `docs/geometry.md`.

## Checked

- Simulator through readsb: baseline to 1 mm, offset to 0.1 deg (target was 1 cm, 2 deg). With 8
  aircraft an alias scored 0.984 against 1.000 (the first version, searching one height only,
  chose it); with 20-30 aircraft the runner-up was 0.60-0.81.
- Model-made rows: a site guessed 290 m wrong is recovered within 15 m.
- Real recording: see the table in `docs/geometry.md`. Assuming O'Hare gives no fit (R 0.12);
  fitting the site gives R 0.82 at 41.88096, -87.64297, baseline 3.83 m at bearing 149 deg.
  Held-out aircraft: R 0.82, 42% within 20 deg, median 25 deg. Stable across halves of the
  recording, odd/even aircraft, starting points and assumed height (within about 50 m and 3 cm).
- Check (c) of the plan, against the drift detector: the offset fitted per minute with the
  antennas fixed shows no trend or step (scatter about 8 deg), as the drift detector found.

## Deviations

- The plan asked for the site "optionally"; it turned out to be needed: the config's O'Hare
  point is about 25 km off. The site is fitted in east and north only.
- The site found is a measurement, not yet confirmed. Ask the professor for the antenna position.

## Not done

- Ground aircraft are left out by default (`--ground` uses them); their coherence is low.
- Only one pair (rx2 against rx1); the code takes any stream name, so more antennas fit one by one
  against the reference. A joint fit of three or more is for when they exist.
