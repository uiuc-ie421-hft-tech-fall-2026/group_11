---
phase: 17-signal-direction
plan: 01
requirements: [SIG-01, SIG-02]
completed: 2026-12-19
---

# Plan 17-01 summary: per-aircraft direction and strength checks, measured

## Built (`backend/src/adsb_trust/direction/`)

- `model.py`: the fitted antennas, expected phase from a claimed position, and a
  direction-dependent phase correction (Fourier in azimuth, powers of elevation, ridge least
  squares) whose size is chosen by cross-validation over aircraft, or none.
- `check.py`: V-test score (mean cos of the residual) over the past window; `unknown` with too
  few messages or a claim nearer than a set distance; V-test `luck`.
- `strength.py`: log-distance path loss fitted to the data, robust to outliers.
- `evaluate.py`: fakes made from real messages (claim turned 2/10/90 deg; ground transmitter at
  2/15 km with the real error added; fixed-level transmitter for strength), settings chosen on odd
  addresses at a false-alarm limit per check, results on even ones, per check and per aircraft.
- `adsbt direction evaluate` and `adsbt direction check` (verdict per aircraft every 10 s, using
  the evaluated settings and correction with `--settings`).
- `drift/measure.py` now records each message's level on the reference stream (`level_db`).
- Docs: `docs/signal.md`.

## Results (66 held-out aircraft; see `docs/signal.md`)

- Correction: median phase error 22 -> 16 deg on held-out aircraft (order 12 chosen).
- 1% false alarms per check: fake aircraft caught within 120 s 51-82%, within 300 s 72-87%;
  8% of honest aircraft flagged at least once within 120 s.
- 5%: caught within 120 s 79-100%; honest aircraft flagged 19%.
- Strength: a loud fixed transmitter is caught 98%; one at a typical level 24-33%.
- On all 117 aircraft with the 1% settings: 3,432 consistent, 62 inconsistent, 1,224 unknown checks.

## What went wrong on the way

- First statistic (share of messages within a tolerance): at 1% false alarms its threshold fell to
  0%, so it caught nothing; at a lower threshold it caught steady offsets but not random ones
  (2 deg turned caught more than 90 deg). Replaced by the V-test score.
- Without a correction, honest aircraft due east and west-north-west were off by a steady 90-150
  deg (antenna and building effects), which forced the threshold down. Added the correction.
- The correction overfitted a small made-up fleet (36% of honest checks flagged); its size is now
  chosen by cross-validation.

## Limits and notes for 17-02 and 18

- One pair of antennas: fakes on a matching ambiguity cone pass until they move off it.
- Near, low honest aircraft do not match well; they are most of the false alarms. Phase 18 should
  require repeated flags or combine checks before calling an aircraft spoofed.
- `luck` treats messages as independent and is optimistic for slow-moving fakes.
- Only rx2 against rx1, one 19.5-minute recording.
