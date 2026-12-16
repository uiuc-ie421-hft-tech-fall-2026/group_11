# Antenna calibration from parked aircraft

**Goal (Professor Lariviere, 2026-12-14):** work out where our other antennas are, relative to one
whose position we know, using aircraft that are completely stopped at the gate.

**Status:** works on simulated data. Not yet tried on real captures.

## How it works

A parked aircraft says where it stands and does not move. When two antennas hear the same message,
the difference in arrival time depends on how much further one antenna is from that aircraft, plus
the difference between the two receivers' clocks. Enough aircraft at different gates leave only one
antenna position that fits.

1. **Find parked aircraft** (`calib/parked.py`): surface messages with speed zero for at least 30 s
   and reported positions within 15 m of each other.
2. **Line up the clocks** (`calib/match.py`): receivers start counting at arbitrary values, so the
   offset is found by a vote over identical messages, then the rate difference by a line fit.
3. **Solve** (`calib/solve.py`): all antenna positions, all clocks (which wander) and a small
   correction per aircraft, together. The methods and papers are cited in each file.

## Try it

```bash
uv run --project backend adsbt calib sim data/calib/demo --scenario airport
uv run --project backend adsbt calib solve data/calib/demo/calibration.toml \
  --truth data/calib/demo/truth.json --out data/calib/demo/report.json
```

## Use it on real captures

Record each receiver's Beast output (port 30005) over the same period, for example
`nc HOST 30005 > A1.beast`, and write a `calibration.toml` next to the files:

```toml
ground_alt_m = 170.0     # height of the apron above the WGS84 ellipsoid (not sea level)
shared_clock = false     # true only if the receivers run from one clock

[reference]              # the antenna whose position is surveyed
name = "A0"
capture = "A0.beast"
lat = 41.9666
lon = -87.9008
alt_m = 200.0            # also above the ellipsoid

[[antenna]]
name = "A1"
capture = "A1.beast"
alt_m = 212.0            # please give this: the data cannot tell height
alt_sigma_m = 5.0        # how sure you are of it
```

Map heights are above sea level. Around Chicago subtract about 34 m to get the height above the
ellipsoid (check the exact value with NOAA's geoid calculator, https://geodesy.noaa.gov/GEOID/).

## What limits it

- **Height must be given.** Parked aircraft are all at about the same height, so moving an antenna
  up or down hardly changes the data. Without `alt_m` the answer is marked weak.
- **readsb stamps weak signals up to about 150 ns (45 m) later than strong ones.** This fixed error is
  the main limit. Aircraft positions being metres off comes next. More gates help; a longer recording
  of the same aircraft does not.
- **Gates must lie in different directions.** One distant airport is nearly a single direction.
- **Antennas on one roof cannot be told apart** this way: their spacing is smaller than the error.

## How accurate

Simulated, with 12 gates around an airport: median error 86 m, and one antenna in ten off by more than
about 300 m. With 30 gates: 61 m. From downtown, using O'Hare and Midway: 199 m. All cases, the readsb
measurement and the assumptions are in [`report.md`](../report.md).

## Reading the report

`+/-` is one standard deviation. `ok` means every horizontal error bar is under 50 m, no other
position fits, and the height was given. `weak` comes with the reason. `failed` means no position.
