# Antenna calibration from parked aircraft: results so far

**Work in progress (2026-12-15).** Simulated and synthetic data only; no real capture tried yet.
Idea: Professor Lariviere. Method and sources: `docs/calibration.md`, `CREDITS.md`.

## readsb timestamp precision (measured on synthetic IQ, readsb 5a43f40, 10 s per row)

| Amplitude | SNR | Decoded | Mean delay | Scatter |
|---:|---:|---:|---:|---:|
| 0.9 | 39 dB | 2642/2643 | 199778 ns | 24 ns |
| 0.3 | 30 dB | 2642/2643 | 199785 ns | 25 ns |
| 0.1 | 20 dB | 2642/2643 | 199817 ns | 30 ns |
| 0.05 | 14 dB | 2619/2643 | 199878 ns | 44 ns |
| 0.03 | 10 dB | 411/2643 | 199926 ns | 39 ns |

The fixed delay cancels out. Its shift of about 150 ns (45 m) from strong to weak signals does not.

## Findings

- Parked aircraft cannot determine antenna height; it must be supplied.
- With 50 ns fixed error per aircraft and antenna and 10 m aircraft position error, the base case
  (airport, 12 gates, 4 antennas, 3 runs) had a median horizontal error of 88 m; the solver's own
  estimate was 103 m, and 94% of errors were within 2 sigma.
- Earlier, more optimistic figures (errors of tens of metres or less) left out the fixed error.
- At least 4 parked aircraft are needed, in different directions.

## Accuracy study (10 runs per case; INCOMPLETE if rows are missing)

Rerun with `uv run --project backend adsbt calib study --runs 10`.

| Case | Median error | 90% below | Solver's own estimate | Within 2 sigma | Solved |
|------|---:|---:|---:|---:|---:|
| Airport, 12 gates, 4 antennas (base case) | 86 m | 298 m | 135 m | 93% | 30/30 |
| Airport, 6 gates | 198 m | 1211 m | 182 m | 88% | 30/30 |
