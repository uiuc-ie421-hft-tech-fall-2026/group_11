# Multi-receiver tests: the drift tracker with many antennas

Tests that the drift tracker (`backend/src/adsb_trust/drift/track.py`) gives every antenna its
own correct answer when there are many of them. No product code changed: the tracker passed every
test.

## Why

The tracker decides, window by window, whether an antenna is drifting. Until now it was only tested
with **two** antennas. The plan is 4-8+, and clock sync now allows antennas on several receivers.
With many antennas there are failures that two-antenna tests cannot show:

- one antenna's drift leaking into another antenna's result,
- a fixed hardware difference (a longer cable) being taken for drift,
- one quiet or dead antenna breaking the reports of the others,
- a reflection seen by one antenna making the others drop a good aircraft,
- alarms raised while the tracker is unsure.

The clock-sync work already has a three-antenna test, but it runs the whole pipeline (IQ, readsb),
is slow and cannot aim at these cases. These tests feed measurements straight into the tracker.

## How the tests work

`backend/tests/drift/test_multi_receiver.py` has its own helper, so `test_track.py` is unchanged.
Each antenna is described by an `Antenna`:

| Field | Meaning |
|---|---|
| `phase_per_s`, `gain_per_s`, `time_per_s` | drift: how fast it changes |
| `cable_deg`, `cable_db`, `cable_ns` | a fixed difference that never changes (cable, amplifier) |
| `quiet` | a stretch of time with no measurements (antenna down) |
| `reflection` | one aircraft jumps by some degrees on this antenna only, from a given time |

`run()` parks 4 (or 6) aircraft for 100 s. Every second each aircraft sends a surface position, and
each antenna reports its difference from the reference rx1: the aircraft's own value (each aircraft
is in its own direction, so each has different fixed values) plus the antenna's cable, drift and
reflection. The tracker runs in 10 s windows with a 20 s baseline, as in `test_track.py`.

`check()` compares every reported window with the answer: drift = rate × time since the first
window, within 0.5°, 0.01 dB and 0.5 ns, and alerts raised for exactly the quantities past their
limits (15°, 1 dB, 50 ns), no more and no fewer.

No IQ and no decoder, so all 10 tests run in under a second, on Windows as well.

## The tests

| Test | Setup | Result |
|---|---|---|
| `test_only_the_drifting_antenna_is_flagged` | 3 antennas, only rx3 drifts (0.5°/s) | rx3 +45.00° DRIFT: phase; rx2 and rx4 0.00°, no alerts |
| `test_fixed_cable_offsets_are_not_drift` | fixed offsets up to 179°, 3 dB, 1500 ns, one next to the ±180° wrap | every window 0.00, no alerts |
| `test_each_antenna_drifts_in_its_own_quantity` | rx2 phase, rx3 gain, rx4 time | +36.00° / +1.80 dB / +90.0 ns, each flagged only for its own |
| `test_other_antennas_do_not_change_an_antennas_result` | rx2 alone, then among 7 antennas (drifting, cabled, quiet, reflected) | rx2's 10 reports identical in both runs |
| `test_a_quiet_antenna_does_not_disturb_the_others` | rx4 silent 30-70 s while rx2 and rx3 drift | rx4 "none" while silent; rx2 and rx3 right in every window |
| `test_an_antenna_that_comes_back_carries_on_from_its_baseline` | rx4 drifts 0.2°/s and is silent 30-60 s | after it comes back: same baseline, +18.00° at the end, right |
| `test_a_reflection_on_one_antenna_is_left_out_only_there` | aircraft 2 jumps 40° on rx3 only | rx3 leaves it out (uses 3), rx2 keeps it (uses 4); no alerts |
| `test_eight_antennas_two_drifting` | 8 antennas, 6 aircraft, all with different cables, rx5 and rx7 drifting | flagged exactly rx5 (+54.00°, phase) and rx7 (+2.70 dB, gain) |
| `test_fast_drift_past_half_a_circle_on_one_antenna` | rx3 turns 2.5°/s, every aircraft crosses ±180° | +225.00° at the end, right through the wrap; rx2 unaffected |
| `test_disagreement_on_one_antenna_is_reported_not_alarmed` | two of rx3's four aircraft jump 60° at once | rx3 "low, the aircraft disagree", +30° and no alert; rx2 right throughout |

Run them and see each answer next to what it should be:

```bash
cd backend
uv run pytest -s -q tests/drift/test_multi_receiver.py
```

## Checking that the tests can fail

A test that always passes proves nothing. So, one at a time, a bug was put into the tracker and the
tests were run:

| Bug put in | Caught by |
|---|---|
| every antenna reads the first antenna's measurements | 6 tests |
| all windows pile into the first one | 6 tests |
| phase not wrapped at ±180° | `test_fast_drift_past_half_a_circle_on_one_antenna` |
| alerts raised while unsure | `test_disagreement_on_one_antenna_is_reported_not_alarmed` |
| aircraft far from the others never left out | `test_a_reflection_...`, `test_disagreement_...` |
| a left-out aircraft still updates its baseline (during its first 20 s) | not caught |

The last two tests were added because the first eight did not catch the wrap and the unsure-alarm
bugs. The one bug not caught is about how an aircraft's baseline is averaged in its first 20 s; it
does not depend on the number of antennas, and the two-antenna tests in `test_track.py` do not cover
it either. It is left for a later test of the baseline itself.

## What this shows

- Each antenna's drift is worked out from its own measurements only: adding, removing, silencing
  or disturbing other antennas leaves its result exactly the same.
- Fixed differences between antennas, however large, are not drift.
- An antenna that goes quiet says "none" and picks up again from its baseline when it comes back,
  provided the same aircraft are still there and its drift moved less than half a circle meanwhile.
- A reflection or a disagreement on one antenna stays on that antenna, and never raises an alarm.
- Eight antennas behave exactly like two.

## Results

Linux, readsb 3.16.22: 10 new tests pass in under a second. Full suite: 298 passed, 11 skipped;
`tests/ingest/test_convert_cli.py::test_committed_fixture_recording_is_current` fails on `main` too
and is not touched here. ruff, ruff format, mypy and lint-imports clean.

## Files

| File | Change |
|---|---|
| `backend/tests/drift/test_multi_receiver.py` | new, 10 tests |
| `docs/multi-receiver-tests.md` | new, this page |
