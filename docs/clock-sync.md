# Clock sync: comparing antennas on different receivers

The drift detector can now compare antennas that sit on **different receivers** (separate Pluto+
boxes, each with its own clock). Until this change it refused them. This page covers what was built,
why, what it can and cannot measure, and how to check it.

## Why

The professor wants 4-8+ antennas, more than one receiver can take, so some antennas will be on
another box. The drift detector compares the **same message** in each antenna's samples. On one box
that message sits at the same sample number in every file. On another box it does not:

- the box started recording at another moment, so every message is shifted, and
- its sample clock runs a few parts per million fast or slow, so the shift **grows** over time
  (20 ppm = 20 µs more every second, 72 ms an hour).

Cutting the same sample numbers from both files would compare unrelated pieces of signal. So the
detector refused any stream in another `sync_group`. Clock sync works out where each message is in
the other box's file, so it can be cut in the right place.

## How it works

```
 box A (reference)  ──► readsb ──► messages at samples a ─┐
                                                          ├─► same bytes = pairs (a, b)
 box B (other)      ──► readsb ──► messages at samples b ─┘           │
                                                                      ▼
                                    fit the line  b = offset + ratio × a
                                                                      │
 every message of a parked aircraft in box A, at sample a  ──►  cut box B at offset + ratio × a,
                                                                 moved by the part of a sample left
                                                                      │
                                                                      ▼
                                                     compare as before: phase, gain, time
```

1. **Decode both boxes.** Before, only the reference stream was decoded. Now the first stream of
   every other receiver is decoded too (a second readsb).
2. **Pair the messages.** The same bytes heard by both boxes are one broadcast, so their sample
   numbers `(a, b)` belong together.
   - **First lock:** aircraft repeat identical bytes, so a message can have look-alikes in the other
     file. Over the first quarter second, the true pairs all share nearly the same `b − a`; the
     look-alikes do not. The most common `b − a` (a histogram) is taken as the offset.
   - **After that:** each message is looked for near where the current fit puts it (20 µs, plus
     the most the clock could have run off since the last pair).
3. **Fit the line** `b = offset + ratio × a` by least squares. Pairs far from the line are dropped and
   the line is fitted again. `offset` is where box A's sample 0 is in box B; `(ratio − 1) × 10⁶` is
   how many ppm box B's clock runs fast. Until the pairs cover 2 s only the offset is fitted, because
   a short stretch cannot tell an offset from a rate. Only the newest 120 s of pairs are fitted, so a
   clock that changes as the box warms up is followed.
4. **Cut in the right place.** The message's position in box B is usually between two samples, so
   the cut is moved by the fraction left over, in the frequency domain (the shape is kept).
5. **Compare as before.** Nothing in the drift tracker changed.

A receiver is measured only once its fit rests on 10 shared messages (`align_min_pairs`); messages
before that are counted as `unaligned`.

## Turning it on

```toml
[drift]
align = "arrival_time"

[[stream]]
name = "rx3"
source = "drift-rx3.toml"
sync_group = "box2"          # any name other than the reference's group
```

Without `align`, a stream in another group is still refused, with a message that says how to turn
it on. `adsbt drift sim` with `--start-offset`, `--ppm` or `--lo` writes this automatically.

| Setting under `[drift]` | Default | Meaning |
|---|---|---|
| `align` | `""` | `"arrival_time"` turns clock sync on |
| `align_search_s` | 1.0 | how far apart the receivers' files may start |
| `align_max_ppm` | 100 | most a sample clock can be off (Pluto crystal: about 25 ppm) |
| `align_tolerance_us` | 20 | how close a pair must be to where the fit puts it |
| `align_min_pairs` | 10 | shared messages needed before the receiver is measured |
| `align_span_s` | 120 | only the newest pairs are fitted, to follow a slow change |

`drift run` and `drift measure` print what they found for each receiver:

```
clock box2: +1500.002 us, +20.0003 ppm (633 shared messages over 40 s, 42 ns rms)
```

## What it can and cannot tell you

| Across receivers | Measured | Why |
|---|---|---|
| **Gain** drift | Yes | not affected by the clock |
| **Phase** drift | Yes, **if** the receivers share an oscillator reference (a 10 MHz / GPSDO cable) | with their own oscillators, two boxes keep turning in phase relative to each other (`--lo` in the simulator); that turn shows up as phase drift |
| **Time** drift | **No** | a delay that grows steadily on one receiver looks exactly like its clock running a little fast, so the clock fit takes it in. Only what the fit leaves shows, about ±10 ns of noise. |
| The receiver's **clock** itself | Yes, separately | the `clock` line: offset and ppm |

Within one receiver nothing changed: time, phase and gain drift are measured as before.

Whether phase can be compared across boxes therefore rests on the first assumption below.

## Assumptions (for now)

These are what the code and the numbers above take to be true until the hardware says otherwise:

1. **Receivers share a 10 MHz reference** (a GPSDO or a common clock cable). One crystal drives
   both a box's sample clock and its local oscillator (the tuner), so with a shared reference the
   boxes stay locked: the phase between them is constant and the baseline takes it in. Phase drift
   across receivers is reported on this basis. If each box has its own crystal, a box 20 ppm off is
   also tuned about 21.8 kHz off (1090 MHz × 20 ppm), its phase spins relative to the other box,
   and phase across receivers is not valid until that steady turn is removed first. Gain and the
   clock line do not depend on this.
2. **Sample clocks are within ±100 ppm, and the files start within 1 s of each other**
   (`align_max_ppm`, `align_search_s`). The Pluto crystal is rated about ±25 ppm.
3. **Receiver gain is fixed** (manual). Automatic gain looks like gain drift.
4. **IQ is sc16q11 at 2.4 MS/s, centred on 1090 MHz**, as for the existing recording.
5. **The clock changes slowly**, over minutes (warming up), not within seconds: the fit follows the
   newest 120 s of pairs (`align_span_s`).

## Results (simulated, readsb 3.16.22)

Three antennas: rx1 and rx2 on one receiver, rx3 on a second receiver that started 1.5 ms late and
runs 20 ppm fast. rx2 and rx3 drift by different known amounts; 40 s, 4 parked aircraft.

| | Found | Truth |
|---|---:|---:|
| box2 start offset | 1500.006 µs | 1500 µs |
| box2 sample clock | 19.9998 ppm | 20 ppm |
| shared messages | 632 over 39.8 s, 43 ns rms | |
| rx2 phase drift (same receiver) | −11.99° | −12° |
| rx2 gain drift | +0.16 dB | +0.15 dB |
| rx3 phase drift (other receiver) | +14.36° | +15° |
| rx3 gain drift | +0.25 dB | +0.25 dB |

rx3's phase reads about 0.6° low. The leftover time error of a few tens of ns, times the aircraft's
carrier offsets (up to ±50 kHz in the simulator), turns phase by a fraction of a degree.

The clock fit alone, on made-up message times with 40 ns of jitter, 10% of messages missed and 5%
wrong pairs:

| Box | Offset found | Rate found |
|---|---:|---:|
| 1.5 ms, 20 ppm | 1499.999 µs | 20.0002 ppm |
| −250 ms, −35 ppm | −250000.003 µs | −34.9997 ppm |
| 0, 0 | −0.001 µs | 0.0002 ppm |
| 800 ms, 90 ppm | 799999.996 µs | 90.0003 ppm |
| 10 ppm then 12 ppm (warming up) | | 11.9991 ppm after the change |

## Tests

`backend/tests/drift/test_align.py`, 16 tests. Each prints what it found next to the true answer:

```bash
cd backend
uv run pytest -s -q tests/drift/test_align.py
```

| Test | What it checks | Needs readsb |
|---|---|---|
| `test_fit_recovers_offset_and_rate` | 1.5 ms / 20 ppm from 800 noisy pairs with 5% wrong ones | no |
| `test_short_stretch_fits_the_offset_only` | under 2 s, ratio stays 1 | no |
| `test_too_few_or_scattered_pairs_give_no_clock` | no guessed fit | no |
| `test_first_lock_is_not_fooled_by_repeated_messages` | look-alike messages are not paired | no |
| `test_first_lock_with_nothing_in_common` | no pairs when nothing matches | no |
| `test_tracker_follows_another_box` (4 cases) | offsets −250 ms to +800 ms, rates −35 to +90 ppm, paired to the end | no |
| `test_tracker_follows_a_clock_that_changes` | 10 → 12 ppm is followed | no |
| `test_tracker_waits_until_it_has_enough_pairs` | not measured before `align_min_pairs` | no |
| `test_align_setting` | the setting is read and checked | no |
| `test_two_receivers_are_lined_up_and_both_drifts_found` | 3 antennas, 2 receivers: both drifts found | yes |
| `test_clock_found_matches_the_simulated_receiver` | the clock matches `truth.json`; messages measured on both receivers | yes |
| `test_steady_time_drift_on_another_receiver_is_taken_for_its_clock` | the limit above, written down as a test | yes |
| `test_without_align_another_receiver_is_still_refused` | still refused without the setting | no |

On Windows, without readsb, the three end-to-end tests are skipped and the rest run.

## Files

| File | Change |
|---|---|
| `backend/src/adsb_trust/drift/align.py` | new: `ClockFit`, `fit_clock`, `first_lock`, `ClockTracker` |
| `backend/src/adsb_trust/drift/measure.py` | decodes each other receiver, cuts at the fitted position, `shift()`; `MeasureStats.clocks`, `unaligned` |
| `backend/src/adsb_trust/drift/config.py` | `align` and its settings; another `sync_group` allowed with `align` |
| `backend/src/adsb_trust/drift/cli.py` | prints the clock of each other receiver |
| `backend/src/adsb_trust/drift/simulate.py` | a second receiver's `drift.toml` gets `align = "arrival_time"` |
| `backend/tests/drift/test_align.py` | new, 16 tests |
| `backend/tests/drift/test_simulate.py` | the second box is now compared; still refused without `align` |
| `docs/drift.md`, `docs/sim-clocks.md` | point here |

## Next

- If assumption 1 turns out not to hold, remove the shared phase turn of the parked aircraft before
  the tracker, so phase can be compared across boxes.
- Try it on a real two-box recording when there is one.
- Multi-receiver tests for the tracker with 4+ streams (`multi-receiver-tests`).
