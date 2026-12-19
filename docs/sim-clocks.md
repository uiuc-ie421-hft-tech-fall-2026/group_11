# Simulator clocks: receivers with their own clock, oscillator and cable

What changed in the drift simulator (`adsbt drift sim`), why it was needed, and how it was
checked. Usage of the new options is also in [`drift.md`](drift.md).

> **Update:** clock sync now exists ([`clock-sync.md`](clock-sync.md)). A simulated second receiver
> gets `align = "arrival_time"` in its `drift.toml` and is compared instead of refused; without that
> setting it is still refused. The rest of this page describes the simulator change as it was made.

## Why

The next calibration task is **clock sync**: comparing antennas that sit on *different* receivers
(separate Pluto+ boxes), which `drift run` refuses today. To know whether clock sync works, it
needs test data with a **known answer**: a second receiver that started, say, 1.5 ms late and runs
20 ppm fast, so the sync code can be checked against those numbers.

Real data cannot give that yet: the only recording has two antennas on **one** receiver sharing one
clock, and with real two-box data the true clock difference would be unknown. The simulator could
already add drift, but **every simulated antenna shared one perfect clock**, so a meaningful test of
clock sync could not be written. This change adds what a second receiver looks like.

## What a second receiver looks like

| Effect | What happens to the samples | Applies to | `SimClock` field | `drift sim` option |
|---|---|---|---|---|
| Started recording at another moment | every message sits at another sample in its file | the box | `start_offset_s` | `--start-offset` (ms) |
| Sample clock a little fast or slow | that gap grows over time (20 ppm = 20 µs more each second) | the box | `rate_ppm` | `--ppm` |
| Tuned a little off 1090 MHz | phase keeps turning, by 360° × offset × time | the box | `lo_offset_hz` | `--lo` (Hz) |
| Longer cable | a fixed extra delay and a fixed phase turn | one antenna | `cable_ns` | `--cable` (ns) |

A burst that reaches an antenna at true time *t* is found in its file at

```
file time = (t + cable) × (1 + rate_ppm / 1e6) + start_offset
```

turned in phase by `−2π × lo_offset_hz × t` (the oscillator) and `−2π × 1090 MHz × cable` (the
cable).

## What was built

- **`drift/simulate.py`**: `SimClock` (the four values plus `box`, the receiver the antenna is on),
  `clocks_of()` (one clock per antenna, checked), and `SimConfig.clocks` (one `SimClock` per
  antenna). Each burst is placed at its file time and turned by the oscillator and cable.
- **One clock per box.** Antennas of one box share its start, rate and tuning; a config that gives
  them different values is physically impossible and is refused. Different cables on one box are
  allowed.
- **`adsbt drift sim`**: `--start-offset`, `--ppm`, `--lo`, `--cable`, for the last antenna (like the
  drift options). Any of the first three puts it on a second receiver, `sync_group = "box2"`.
- **`truth.json`** lists every antenna's clock, so clock-sync tests can check their answer.

## Design choices

1. **Defaults change nothing.** With no clocks set, the files are byte-identical to before, so the
   existing tests and demos are untouched.
2. **A second box is still refused by `drift run`.** Without clock sync the same message sits at
   different samples in each file, so comparing them sample by sample would be wrong. The refusal
   stays until the clock-sync task lines the files up.
3. **Repo rules kept**: sources cited in the module docstring, reproducible output, coverage above
   90%, ruff, mypy and layer checks clean.

## How it was checked

Six tests in `backend/tests/drift/test_simulate.py`. The measurements use `compare()` from
`drift/measure.py`, the same code the detector uses on real data.

| Test | What it shows |
|---|---|
| `test_default_clocks_change_nothing` | old behaviour is unchanged |
| `test_second_box_moves_and_stretches_the_bursts` | every burst lands where the clock formula puts it, including the gap that grows with ppm |
| `test_oscillator_offset_turns_the_phase_steadily` | 0.5 Hz off turns the phase by −180° per second |
| `test_cable_adds_delay_and_a_fixed_turn` | 30 ns of cable reads as 30 ns of delay and the expected phase turn |
| `test_antennas_of_one_box_share_its_clock` | impossible setups are refused |
| `test_sim_cli_puts_a_second_box_in_its_own_sync_group` | the options write the right config and truth, and `drift run` refuses the second box |

**Tolerance in the offset test.** Bursts fall between samples, so rounding to the nearest sample can
look one sample off. The test therefore measures the part of a sample left over, in nanoseconds.
`compare()` reads a shift of a few hundred ns on a 150-sample cut to within about 6 ns, the same
with a plain cable delay and no clock changes, so it is a limit of the measurement, not of the
simulator. The test allows 8 ns per burst and 3 ns on average, which still catches an error of half
a sample (208 ns).

**End to end.** `drift sim --cable 25` then `drift run`: the made-up drift is still reported and the
cable is not (the baseline takes it in). `drift sim --ppm 20 --start-offset 1.5` then `drift run`:
refused with a clear message.

**Results** (Linux, readsb built): 48 drift tests pass (42 before, 6 new); ruff, ruff format, mypy
and lint-imports clean. `tests/ingest/test_convert_cli.py::test_committed_fixture_recording_is_current`
fails on `main` too and is not touched here.

## Try it

```bash
# same receiver, longer cable: not drift
uv run --project backend adsbt drift sim data/drift/cable --seconds 50 --cable 25
uv run --project backend adsbt drift run data/drift/cable/drift.toml

# second receiver: lined up by clock sync (refused if you remove align = "arrival_time")
uv run --project backend adsbt drift sim data/drift/box2 --seconds 5 --ppm 20 --start-offset 1.5
uv run --project backend adsbt drift run data/drift/box2/drift.toml
```

```python
from pathlib import Path

from adsb_trust.drift.simulate import PERFECT, SimClock, SimConfig, write_sim
from adsb_trust.drift.config import AddedDrift

clocks = (PERFECT, PERFECT, SimClock("box2", start_offset_s=0.0015, rate_ppm=20.0))
write_sim(SimConfig((AddedDrift(),) * 3, clocks=clocks), Path("data/drift/three"))
```

## What it enables next

Clock sync can now be tested against a known answer:

1. Simulate two boxes: `--start-offset 1.5 --ppm 20`.
2. Run the clock-sync code on the files.
3. Check that it recovers 1.5 ms and 20 ppm (from `truth.json`).
4. Check that after lining up, the detector reports the same drift as for one box.
