# Antenna geometry (Phase 16)

Where are our antennas, relative to each other, and what does each one add to a signal? Phase 16
answers that from the aircraft themselves, as Professor Lariviere suggested (2026-12-16): every
aircraft says where it is, so it is a reference source in a known direction. Phase 17 then turns
it around and checks whether a signal really comes from where its aircraft claims to be.

## Measure every message (plan 16-01)

```bash
PATH="$PWD/.tools/bin:$PATH" uv run --project backend adsbt geometry measure configs/drift.toml \
    --out data/geometry/measured.jsonl
```

The same streams as `adsbt drift` (see [drift.md](drift.md)). readsb finds each message in the
reference stream, and every other stream is compared with it, as in `drift measure`, but for every
aircraft, not only parked ones. Each row also has where the aircraft was:

| Field | Meaning |
|-------|---------|
| `t` | Seconds since the first sample |
| `icao`, `tc` | Aircraft address; ADS-B type code (left out for DF11 squitters) |
| `stream` | The stream compared with the reference |
| `level_db` | Mean power of the message on the reference stream, dB full scale |
| `phase_deg`, `gain_db`, `time_ns`, `coherence` | As in `drift measure` |
| `lat`, `lon`, `alt_ft`, `ground` | The aircraft's position at that moment, as it reports it |
| `position` | `own`: decoded from this message; `interpolated`: between the positions before and after |

A message gets a position only if the aircraft sent positions no more than 10 s apart around it
(60 s on the ground, where a parked aircraft reports every 5 s or so). Otherwise the position fields
are left out. The summary on the screen says how fast it ran and how many rows have a position.

## Try it without a radio

```bash
uv run --project backend adsbt geometry sim data/geometry/demo
PATH="$PWD/.tools/bin:$PATH" uv run --project backend adsbt geometry measure \
    data/geometry/demo/drift.toml --out data/geometry/demo.jsonl
```

Two made-up antennas 3 m apart (rx2 at 2.4 m east, 1.8 m south, 0.3 m up, with a 40 degree cable
offset) hear six made-up aircraft 8 to 60 km away. Each antenna hears each burst later by its
exact distance over the speed of light and turned by the same distance in wavelengths, so the
measured phase can be checked against the plane-wave model:

    phase(rx2) - phase(rx1) = 360 * b.u / wavelength + offset

with `b` the vector from rx1 to rx2, `u` the direction to the aircraft and a wavelength of 0.275 m
at 1090 MHz. On the simulator the measured phase follows this to 0.4 degrees (standard deviation).

## Fit where the antennas are (plan 16-02)

```bash
uv run --project backend adsbt geometry fit data/geometry/measured.jsonl \
    --site 41.8789,-87.6359,180 --fit-site --out data/geometry/fit.json
```

Finds the vector from the reference antenna to the other one (east, north, up) and the fixed phase
offset of its cables, from airborne aircraft with coherence 0.8 or more. `--site` is the reference
antenna's position, or a guess at it; with `--fit-site` the fit moves it too (east and north). It
then fits again on aircraft with odd addresses only and checks on the even ones it did not see.

How it works (details in `backend/src/adsb_trust/geometry/fit.py`):

- The cost is `sum of w * (1 - cos(residual))`: weighted least squares for small errors, but one
  bad message (a reflection, a wrong position) can only add so much. `w` comes from the coherence.
- `R`, from 0 to 1, says how well the messages agree with the answer; 1 is perfect.
- The cost has a peak about every wavelength, so a grid over places within `--radius-m` (5 m)
  finds the candidates, and each is refined. If a clearly different candidate fits nearly as well
  (`next best peak` close to `R`), the data cannot tell them apart: more aircraft in more
  directions, or a third antenna, would.

### On our recording

| Assumed site | R | rx2 from rx1 | Held-out aircraft: within 20 deg | Median error |
|---|---|---|---|---|
| O'Hare (the config's point) | 0.12 | no fit (0.1 m) | 14% | 78 deg |
| Willis Tower | 0.67 | 3.85 m | 26% | 43 deg |
| Fitted: 41.88096, -87.64297 | **0.82** | **3.83 m** at bearing 149 deg, 7 cm lower | **42%** | **25 deg** |

- The antennas are downtown, about 600 m west of Willis Tower, not at O'Hare. The fitted site
  agrees to about 50 m between the two halves of the recording, between odd and even aircraft,
  and whatever the start (up to 2 km away). Statistical error is a few metres; the assumed
  height (180 m or 20 m) moves it by about 30 m. **Please confirm with the professor.**
- rx2 is 3.83 m from rx1 (12.6 ft; "about 10 ft" was the description), towards the south-east,
  at the same height to within 7 cm.
- The cable offset is 273 deg. Fitted minute by minute with the antennas held fixed, it scatters
  by about 8 deg with no trend and no step, in line with the drift detector (`report.md`). Fitting
  the antennas again on a part of the recording moves the offset more (up to 33 deg between the
  halves), because it trades off against small changes in the baseline: compare offsets only with
  the antennas held fixed.
- Remaining error (median 25 deg) is likely from interpolated positions, barometric instead of
  true heights, and reflections.

On the simulator, the fit finds the antenna to within a millimetre and the offset to 0.1 deg; with
only 8 aircraft an alias peak fits almost as well (R 0.98 against 1.00), with 20 to 30 it does not.

## With Jatin's offset solver

`adsbt geometry fit` prints the fitted antenna positions in the form `drift.toml` needs for the
offset solver (`method = "solve_offsets"`, [offset-solver.md](offset-solver.md)). On our
recording, with those positions and `ground_alt_m = 200`, the solver settles on a cable phase of
-133 deg for rx2 (steady to about 1 deg; 3 to 5 parked aircraft used, the rest left out as
reflections). Our fit says 273 deg (-87 deg). The gap is the direction-dependent phase found in
Phase 17 (`docs/signal.md`): with that correction, our model gives -162 deg towards O'Hare and
-96 deg towards Midway, and the solver's single offset over a mix of parked aircraft at both lies
between them. A single cable offset does not describe these antennas; the offset depends on
direction. (The correction was learned from airborne aircraft, so at ground level it is an
extrapolation.)

## What one pair of antennas can tell

rx1 and rx2 are 3.83 m, about 14 wavelengths, apart, so the phase turns through about 28 full
circles from one end of the baseline to the other. One phase reading fits many directions, so a pair cannot
draw a single bearing line. It can check a claimed position: that position predicts one reading,
and a transmitter somewhere else rarely keeps matching as its fake aircraft moves. A third antenna,
off the line or higher up, removes most of the ambiguity. Details and open questions:
`.planning/phases/16-antenna-geometry/16-CONTEXT.md`.
