# Offset solver: each antenna's own time and phase offset

The drift detector says when an antenna **changes**. The offset solver says what each antenna's
fixed offsets **are**: how much delay and phase its own path (antenna, cable, amplifier, receiver
input) adds compared with the reference antenna. Those are the numbers direction finding and
beamforming have to remove before they can turn time and phase differences into angles.

## How it works

A parked aircraft broadcasts its own position, and every antenna's position is in the config. So
for each parked aircraft, geometry says how much farther its signal travels to an antenna than to
the reference antenna:

```
path difference  Δd = |aircraft − antenna| − |aircraft − reference|     (metres)

measured time  = Δd / c            + τ     τ: the antenna's time offset (ns)
measured phase = −360 × Δd / λ     + φ     φ: its phase offset (degrees, mod 360)
```

`c` is the speed of light and `λ` = 27.5 cm, the wavelength at 1090 MHz. The measured time and
phase are what the drift detector already measures for every message (`compare()`). What is left
after subtracting the geometry is that aircraft's estimate of τ and φ.

```
  ✈ parked aircraft (position from its own broadcast)
   \        \
    \        \        the two paths differ by Δd: geometry
     \        \
   rx1 ●──────● rx2   (positions from the config)

   offset = measured − geometry
```

The estimates of all parked aircraft are combined:

1. **Per aircraft**: the mean time and mean phase of its messages (phase as unit vectors), with a
   weight of `messages × coherence²`, so a well-heard aircraft counts more.
2. **Per antenna**: start from the weighted **median** time and phase over the aircraft. A median
   cannot be dragged by one bad aircraft; a mean can.
3. **Leave out** aircraft far from that (`offset_outlier_ns`, `outlier_deg`): most likely heard
   through a reflection. Then take the weighted means of the rest, and repeat until nothing changes.

Everything heard so far is used, so the answer gets steadier as time goes on.

### Positions in metres

Antennas are metres apart and parked aircraft hundreds of metres away, so paths differ by
centimetres, and at 1090 MHz one centimetre is 13° of phase. `drift/geometry.py` therefore converts
latitude, longitude and height to Earth-centred coordinates (WGS84) and then to a local
east-north-up frame around the reference antenna. The round trip is exact to a micrometre.

## Turning it on

> **The positions below are made up.** They put the antennas at O'Hare, where the simulated
> aircraft are parked. The real antennas are elsewhere (downtown, about 25 km away), so these
> numbers must not be used on a real recording: wrong positions give wrong offsets. Take the
> positions from a survey of the antennas, or from a fit of the antenna positions to the aircraft,
> and see "Checking the antenna positions" below.

```toml
[drift]
method = "solve_offsets"
ground_alt_m = 200.0               # height of the parked aircraft (the airport)

[[stream]]
name = "rx1"
source = "drift-rx1.toml"
position = [41.978600, -87.904800, 215.0]   # MADE UP: latitude, longitude (degrees), height (m)

[[stream]]
name = "rx2"
source = "drift-rx2.toml"
position = [41.978600, -87.904764, 215.0]   # MADE UP
```

Every stream needs a `position`; the config is refused otherwise, with the names of the streams
that lack one. Report lines use the same columns as the drift report, but they are **offsets from
the reference** rather than drift:

```
   window (s) stream      phase      gain      time  planes  notes
        30-40 rx2     +138.7 deg        -   +2.4 ns       4
        30-40 rx5      -94.0 deg        -         -       4
```

`gain` is not solved (`-`). A stream on **another receiver** shows no time offset (`-`): clock sync
lines that receiver up by arrival time, which takes in its delay, so its time offset cannot be told
apart from its clock (see [`clock-sync.md`](clock-sync.md)). Its phase offset is reported.

## Assumptions (for now)

1. **Antenna positions are as configured.** The tests use made-up positions. Phase offsets need
   the antennas' positions relative to each other to about **1 cm** (1 cm = 13°). Where the
   antennas are as a whole matters too: tens of metres off moves phase offsets by a degree or two,
   200 m by several degrees, a kilometre by tens of degrees (see below). Time offsets are content
   with metres.
2. **Parked aircraft's broadcast positions are good to about a metre.** Surface positions are
   rounded to about 1.3 m by the ADS-B encoding; at 500 m away that moves an estimate by a few
   degrees, which averaging over aircraft in different directions brings down.
3. **Receivers share a 10 MHz reference**, as for clock sync, so phase offsets of antennas on
   another receiver are constant.
4. **Offsets do not change while they are being measured.** The drift detector watches for change.
5. **Parked aircraft are at one height** (`ground_alt_m`), the airport's.

## Checking the antenna positions

A wrong antenna position makes every aircraft's estimate wrong. If the aircraft are in different
directions, they are wrong by different amounts and disagree; the solver then reports **low**
confidence with the reason "check the antenna positions" instead of an answer that looks right.
It does so when at least half the aircraft had to be left out, or when their time estimates are
more than `offset_max_spread_ns` (2 ns) apart.

If all aircraft are in nearly the same direction, a wrong position turns that direction for all of
them alike, they agree on a wrong answer, and nothing in the data can show it. Seen from downtown,
the aircraft parked at O'Hare are all within about 2 degrees of each other.

Antennas downtown, aircraft parked at O'Hare only, or at O'Hare and Midway (two directions), with
the positions typed in wrongly by the distance shown (phase error, worst antenna of three):

| Position off by | O'Hare only | O'Hare and Midway |
|---|---|---|
| 0 (right) | ok, within 0.1° | ok, within 0.1° |
| 50 m | ok, 2° wrong | 2 of 3 ok (≤ 4° wrong), 1 flagged |
| 200 m | ok, 8° wrong | all flagged |
| 1 km | **ok, 39° wrong** | all flagged |
| 3 km | **ok, 111° wrong** | 2 flagged, 1 ok but 111° wrong |
| 25 km (the example config, antennas typed in among the aircraft) | all flagged | all flagged |

So:

- The made-up example above, used on the real recording, is caught.
- With aircraft in several directions, positions off by a few hundred metres or more are caught
  most of the time, not always: an antenna can line up by chance (3 km in the table).
- With aircraft in one direction, positions off by up to about 10 km are **not** caught.

The positions have to be right to begin with. This check is a safety net for gross mistakes, not a
way to find the positions. A fit of the antenna positions to the aircraft can supply them; this
solver then takes those positions and finds each antenna's time and phase offset.

## Results

### Five antennas on two receivers, from simulated radio samples (readsb 3.16.22)

rx1-rx4 on one receiver, rx5 on a second receiver that started 1.5 ms late and runs 20 ppm fast;
every antenna with its own cable delay and electronics phase, 2-3 m apart on one roof, 15 m above
four aircraft parked about 450 m away. 40 s.

| Antenna | Phase found | Phase truth | Time found | Time truth |
|---|---:|---:|---:|---:|
| rx2 | +138.72° | +139.00° | +2.38 ns | +2.50 ns |
| rx3 | +11.92° | +10.88° | −1.15 ns | −1.20 ns |
| rx4 | −8.25° | −9.60° | +3.87 ns | +4.00 ns |
| rx5 (other receiver) | −93.95° | −92.40° | not reported | taken in by clock sync |

Clock sync on the same run: `+1500.003 us, +20.0000 ppm` (truth 1500 µs, 20 ppm).

Every phase is within 1.6° and every time within 0.15 ns. The remaining error comes mostly from
the aircraft's rounded positions (assumption 2). "Truth" includes the cable's own phase: a 2.5 ns
cable turns phase by −360° × 1090 MHz × 2.5 ns = −981°, which is +99° mod 360, plus rx2's 40° of
electronics, giving 139°.

### From measurements fed straight into the solver (no radio samples)

Four antennas, six aircraft in different directions, rx3 hearing one aircraft through a reflection
(1.5 m longer path), rx4 on another receiver: phases within 4°, times within 0.1 ns, the reflected
aircraft left out on rx3 only (rx3 uses 5, rx2 uses 6), and rx4's time offset not reported.

## Tests

`backend/tests/drift/test_offsets.py`, 16 tests. Each prints what it found next to the truth:

```bash
cd backend
uv run pytest -s -q tests/drift/test_offsets.py
```

| Test | Checks | Needs readsb |
|---|---|---|
| `test_positions_in_metres` | the conversion is exact both ways; one degree of latitude ≈ 111 km | no |
| `test_clean_estimates_give_the_offset` | agreeing aircraft give the offset | no |
| `test_a_reflected_aircraft_is_left_out` | a far-off aircraft is left out (by phase, or by time alone) | no |
| `test_better_heard_aircraft_count_more` | weights decide between clean and noisy aircraft | no |
| `test_an_aircraft_counts_by_its_messages_and_their_coherence` | weight = messages × coherence² | no |
| `test_phase_is_averaged_across_the_wrap` | 179° and −179° average to 180°, not 0° | no |
| `test_solver_needs_every_antenna_position` | refused without positions | no |
| `test_position_in_the_config` | positions read and checked; refused when one is missing or wrong | no |
| `test_offsets_from_measurements_with_a_reflection_and_another_receiver` | the whole solver on exact geometry: offsets, a reflection, another receiver | no |
| `test_offsets_from_simulated_iq` | offsets from simulated radio samples match `truth.json` | yes |
| `test_parts_1_to_4_together` | the combined test below | yes |
| `test_a_wrong_antenna_position_is_not_reported_as_ok` | antennas downtown typed in at O'Hare: every antenna "low: check the antenna positions"; right positions give the right offsets | no |
| `test_a_position_off_by_kilometres_shows_only_with_aircraft_in_several_directions` (1 km, 3 km) | one airport: "ok" but wrong (the limit, written down); two airports: flagged | no |
| `test_correct_positions_stay_ok_with_aircraft_at_two_airports` | the check does not fire on right positions | no |
| `test_aircraft_far_apart_in_time_are_flagged` | phases agree but times scatter by 4 ns: "low"; not used for another receiver | no |

### The combined test: parts 1 to 4 together

`test_parts_1_to_4_together` runs everything built in this work on one simulated recording:

| Part | What the test makes it do | Checked |
|---|---|---|
| 1. Simulator clocks | five antennas on two receivers: own clocks (1.5 ms, 20 ppm), own cables, own electronics, real positions | the recording is made with those |
| 2. Clock sync | rx5's receiver lined up from messages both receivers heard | `clock box2: +1500.003 us, +20.0000 ppm` |
| 3. Many antennas | all five at once, each judged on its own | every antenna "ok" with all 4 aircraft |
| 4. Offset solver | each antenna's offsets from the parked aircraft | phases within 3°, times within 0.6 ns, rx5's time not reported |
| Drift, same layout | drift added to rx3 (phase, 30°/min) and rx5 (gain, 2.4 dB/min) | exactly rx3 and rx5 flagged: +15.01° (truth 15), +1.16 dB (truth 1.2) |

It passes.

### Checking that the tests can fail

One at a time, a bug was put into the solver and the tests run without readsb:

| Bug put in | Caught by |
|---|---|
| wrong sign for the phase from the path | the measurement test |
| reference antenna's distance not subtracted | the measurement test |
| time in seconds instead of ns | the measurement test |
| a time offset reported for another receiver | the measurement test |
| no robust start (a mean instead of a median) | `test_a_reflected_aircraft_is_left_out` |
| per-aircraft weights ignored | `test_an_aircraft_counts_by_its_messages_and_their_coherence` |

All six are caught. The weighting test was added because nothing caught the last bug at first, and
the reflection test found a real bug in the solver (below).

### A bug the tests found

The first version started from the weighted **mean** phase. With one aircraft 63° off (a
reflection), the mean moved about 15° towards it, so every aircraft, good ones included, was more
than 10° from it. Nothing was left, the solver kept them all, and the reflection stayed in. The fix
is to start from the circular **median**, the aircraft closest to all the others, which one bad
aircraft cannot move. The simulated runs had not shown it, because a smaller reflection pulls the
mean less.

## Stage 2, not built: solving the positions too

With one antenna's position known, the others' positions could be solved as well (five unknowns
per antenna instead of two). At 2-3 m spacing, time alone cannot place an antenna (2-7 ns of noise
is 0.6-2 m), and phase can but only as a fraction of a wavelength: about 11 whole wavelengths fit
in 3 m, so the whole-cycle count of every aircraft has to be found as well, as in precise GPS
surveying. That needs aircraft in many directions, ideally some airborne for height. Left for
later.

## Files

| File | Change |
|---|---|
| `backend/src/adsb_trust/drift/offsets.py` | new: `SolveOffsets`, `solve`, weighted and circular medians and means; "check the antenna positions" |
| `backend/src/adsb_trust/drift/geometry.py` | new: latitude, longitude and height to metres and back (WGS84) |
| `backend/src/adsb_trust/drift/track.py` | `solve_offsets` added to `METHODS` |
| `backend/src/adsb_trust/drift/stops.py` | passes each parked aircraft's position on |
| `backend/src/adsb_trust/drift/config.py` | `position` per stream; `ground_alt_m`, `offset_outlier_ns`, `offset_max_spread_ns` |
| `backend/src/adsb_trust/drift/simulate.py` | real antenna and aircraft positions; fixed electronics phase per antenna; true offsets in `truth.json` |
| `backend/tests/drift/test_offsets.py` | new, 11 tests |
| `docs/offset-solver.md` | new, this page |
| `docs/drift.md` | points here |
