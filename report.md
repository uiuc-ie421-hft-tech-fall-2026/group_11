# Calibration drift from stopped aircraft: results

Material for the final report (UIUC Group 11, IE 421), 2026-12-16.

## Question

Have our antennas and receivers drifted? Professor David Lariviere suggested (2026-12-14) using
aircraft that are completely stopped at the gate. They do not move, so if their signals change
between two antennas, our equipment changed.

## Method

1. readsb finds each message in the reference antenna's samples.
2. The same samples are cut from every other antenna, and the phase, gain and time difference is measured.
3. Only aircraft reporting speed zero, and whose position stays put, are used.
4. Each aircraft is compared with its own first two minutes. The change that the aircraft share is the drift.

Details and sources: `docs/drift.md` and the docstrings in `backend/src/adsb_trust/drift/`.

## Data

One recording of two antennas (rx1 and rx2), 2026-12-08, 19.5 minutes, 2.4 million samples per second.

## Results

**The two receivers share a clock and an oscillator.** The same message sits at exactly the same
sample in both recordings at the start, middle and end, and their frequencies differ by no more than
0.06 Hz. Phase can therefore be compared. This says nothing about any other receivers.

**A stopped aircraft is steady enough to use.** For most stops, 30 s averages stayed within about
1-4 degrees, 0.1-0.7 dB and 2-7 ns. A few were much worse, up to 12 degrees, so several aircraft are
compared and the odd one out is dropped.

**No drift beyond the alert limits (15 degrees, 1 dB, 50 ns) was seen.**

| Time | Aircraft | Largest phase change | Largest gain change | Largest time change |
|------|---:|---:|---:|---:|
| 0-780 s | 3-5 | 2.8 degrees | 0.73 dB | 9.4 ns |
| 780-900 s | 1-2 | too few aircraft to judge | | |
| 900-1170 s (new baseline) | 2-4 | 3.9 degrees | 0.42 dB | 5.5 ns |

**A known drift is found.** Drift was added to rx2 by software, on top of the real recording:

| | Added by 765 s | Reported for 750-780 s |
|---|---:|---:|
| Phase (3 degrees/min) | about 37 degrees | 35.4 degrees |
| Gain (0.2 dB/min) | about 2.5 dB | 2.17 dB |
| Time (10 ns/min) | about 125 ns | 122.9 ns |

"Added" is counted from the middle of the first window, which is where the baseline starts.

## Limits

- One recording of 19.5 minutes and one pair of antennas. Slower drift, over hours or days, is untested.
- With fewer than two stopped aircraft there is no reliable answer. That happened for 2 of the 19.5 minutes.
- When too few aircraft connect two periods, the baseline restarts, and drift in between is missed.
- Automatic gain control would look like gain drift. The gain mode of this recording is not known.
- The detector says that the two antennas changed relative to each other, not which one or why.
- Streams must share a clock and an oscillator. No live radio has been tried.

## Tried and dropped

Finding antenna positions from message arrival times. All our antennas are on one roof, and in
simulation the error for antennas 20 m apart was 98 m (median), five times their spacing (closed PR #16).

## Reproduce

```bash
uv run --project backend adsbt drift run configs/drift.toml --out data/drift/report.jsonl
```
