# Antenna calibration from parked aircraft: results

Material for the final report (UIUC Group 11, IE 421). Results of 2026-12-15 and 2026-12-16.
**Everything here is simulated or synthetic. No real capture has been tried.**

## Question

Professor David Lariviere suggested (2026-12-14) using aircraft that are completely stopped at the
gate to work out where our other antennas are, relative to one whose position is known.

## Method

1. Decode surface positions and keep aircraft that report speed zero and do not move.
2. Line up the receivers' unrelated clocks using messages that both heard.
3. For each parked aircraft, the difference in arrival time between two antennas gives a difference
   in distance. Solve for all antenna positions, clocks and small per-aircraft corrections together
   by weighted least squares, with error bars.

Methods and papers: `docs/calibration.md`, `CREDITS.md`, and the docstrings in
`backend/src/adsb_trust/calib/`.

## Result 1: how precisely readsb stamps messages

Synthetic IQ with known burst times, 10 s per row, readsb commit 5a43f40, 2.4 MS/s.

| Amplitude | SNR | Decoded | Mean delay | Scatter |
|---:|---:|---:|---:|---:|
| 0.9 | 39 dB | 2642/2643 | 199778 ns | 24 ns |
| 0.3 | 30 dB | 2642/2643 | 199785 ns | 25 ns |
| 0.1 | 20 dB | 2642/2643 | 199817 ns | 30 ns |
| 0.05 | 14 dB | 2619/2643 | 199878 ns | 44 ns |
| 0.03 | 10 dB | 411/2643 | 199926 ns | 39 ns |

Scatter is small (24-44 ns, 7-13 m of distance) and averages out over many messages. The fixed
delay of about 200 microseconds is the same everywhere and cancels. But the delay grows by about
150 ns (45 m) from strong to weak signals. That does not average out.

## Result 2: how accurate the antenna positions are

10 simulated runs per case, up to 3 unknown antennas per run. Unless the row says otherwise: 5 minutes of data,
50 ns random error per message, 50 ns fixed error per aircraft and antenna, 10 m aircraft position
error, antenna heights known to 5 m. "Error" is horizontal distance from the true position.

| Case | Median error | 90% below | Solver's own estimate | Within 2 sigma | Solved |
|------|---:|---:|---:|---:|---:|
| Airport, 12 gates, 4 antennas (base case) | 86 m | 298 m | 135 m | 93% | 30/30 |
| Airport, 6 gates | 198 m | 1211 m | 182 m | 88% | 30/30 |
| Airport, 30 gates | 61 m | 160 m | 84 m | 97% | 30/30 |
| Airport, only 2 antennas | 180 m | 429 m | 194 m | 85% | 10/10 |
| Airport, aircraft positions good to 3 m, not 10 m | 70 m | 223 m | 144 m | 95% | 30/30 |
| Airport, 200 ns random timing error, not 50 ns | 96 m | 310 m | 145 m | 95% | 30/30 |
| Airport, no fixed path error | 35 m | 112 m | 140 m | 100% | 30/30 |
| Airport, all receivers on one clock | 85 m | 296 m | 134 m | 92% | 30/30 |
| Airport, 15 minutes, not 5 | 86 m | 350 m | 147 m | 95% | 30/30 |
| Antennas 20 m apart on one roof, one clock | 98 m | 194 m | 82 m | 95% | 30/30 |
| Downtown, 12 gates at O'Hare and Midway | 199 m | 541 m | 327 m | 93% | 30/30 |
| Downtown, 30 gates | 144 m | 386 m | 190 m | 92% | 30/30 |
| Downtown, gates at O'Hare only | 13340 m | 33474 m | 34687 m | 85% | 30/30 |

"Within 2 sigma" is the share of east and north errors inside twice the solver's own error bar;
about 95% is ideal. Antennas in one run share the same aircraft, so the runs are not fully
independent and differences of a few metres between rows mean nothing.

## What it means

- **Typical error is about 60-90 m near an airport, with a long tail**: in the base case one antenna
  in ten is off by more than about 300 m. Good enough to check a rough position, not to survey one.
- **More gates help most, of the things we can control**: 198 m with 6 gates, 86 m with 12, 61 m with 30.
- **The fixed timing error is the main limit.** Without it the base case drops from 86 m to 35 m.
  Random timing error hardly matters (86 m to 96 m when four times larger).
- **Recording longer does not help** (86 m for 5 and for 15 minutes), and neither does a shared
  clock (85 m). Both only reduce errors that already average out.
- **Antennas on one roof cannot be located this way**: 98 m error for antennas 20 m apart.
- **Aircraft must lie in different directions.** From downtown, gates at O'Hare alone give errors of
  kilometres; O'Hare and Midway together give 199 m.
- **Height cannot be found**, because all parked aircraft are at about the same level. It must be given.
- Error bars are a little too small with 6 gates (88% within 2 sigma) or 2 antennas (85%).

## Limits of these results

- No reflections, terrain or blocked paths are simulated; every antenna hears every gate.
- Gates and antenna places are invented, spread within 900 m of the airport centre.
- The 50 ns fixed error is our choice, guided by Result 1; the 10 m aircraft position error is an
  assumption. Neither has been checked on real data.

## Next steps

1. Correct timestamps for signal strength, using the curve in Result 1. Removing the fixed error
   entirely more than halved the error in simulation, so this is the most promising step; not tried yet.
2. Try real captures. Needed from the professor: whether the antennas are at separate sites or on
   one roof, one surveyed antenna position, antenna heights, and Beast recordings of the same period
   from every receiver.
3. For antennas on one roof, use carrier phase from raw IQ with synchronised radios instead. That is
   a different project.

## Reproduce

```bash
uv run --project backend adsbt calib study --runs 10
uv run --project backend adsbt calib timing IQ_FOLDER CAPTURE.beast   # decoder timing
```
