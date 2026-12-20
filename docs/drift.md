# Calibration drift

Are our antennas still behaving the way they did a few minutes ago? Every stream is compared with
one reference stream. Only drift is reported; the IQ is never changed.

```bash
uv run --project backend adsbt drift run configs/drift.toml --out data/drift/report.jsonl
```

```
   window (s) stream      phase      gain      time  planes  notes
        30-40 rx2      +15.0 deg +0.25 dB   +9.5 ns       4
        40-50 rx2      +20.0 deg +0.33 dB  +12.8 ns       4  DRIFT: phase
```

To show it on the globe, write to `data/live/drift.jsonl` and add `--speed 1` when the input is a
recording. The panel reads that file every 5 seconds and says when it stops changing. A replayed
recording is reported once, also when the globe's own replay repeats.

`DRIFT` means a limit in `[drift]` was passed. With too few aircraft, or aircraft that disagree,
the line says so and never raises an alert. Unknown values are a dash (left out of the JSON).
Results on our own recording are in `report.md`.

## Configure the streams

`configs/drift.toml` lists one `[[stream]]` per antenna, and which one is the reference. Each
`source` is an IQ source file in the same format as `configs/iq-source.toml`:

| Want | Change |
|------|--------|
| Another antenna | Add a `[[stream]]` block and a source file |
| A recording inside a `.tar.gz` | `path` is the archive, `member` the file in it; it is not unpacked to disk |
| Live over the network | `kind = "tcp"` in the source file |
| Both inputs of one Pluto+ | `kind = "pluto"`, `channels = 2`, and two streams with `channel = 0` and `1` (not yet tried on hardware) |

All streams must be 2.4 MS/s. Streams of one `sync_group` share a clock and an oscillator and must
start at the same sample (`offset_samples` skips ahead if one does not).

Streams on another receiver get their own `sync_group`. They are compared only with
`align = "arrival_time"` under `[drift]`: each other receiver's first stream is decoded too, and
messages both receivers heard give its start offset and clock rate. `drift run` prints what it found
(`clock box2: +1500.002 us, +20.0003 ppm ...`). Phase across receivers is only meaningful if they
share an oscillator reference, and a steady time drift on another receiver is taken for its clock.
Details: [`clock-sync.md`](clock-sync.md).

## Try it without a radio

```bash
uv run --project backend adsbt drift sim data/drift/demo --phase 30 --gain 0.5 --time 20
```

This writes IQ from two made-up antennas that hear the same parked aircraft. The second one drifts
by 30 degrees, 0.5 dB and 20 ns per minute (`truth.json`).

The last antenna can also have its own cable or sit on a second receiver with its own clock, to
test what happens with several boxes:

| Option | Meaning |
|--------|---------|
| `--cable 25` | 25 ns more cable on the last antenna (same receiver): a fixed delay and phase, not drift |
| `--start-offset 1.5` | the last antenna is on a second receiver that started 1.5 ms later |
| `--ppm 20` | ...whose sample clock runs 20 parts per million fast |
| `--lo 0.5` | ...and that tunes 0.5 Hz above 1090 MHz, so its phase keeps turning |

With any of the last three the antenna gets `sync_group = "box2"` in `drift.toml`, together with
`align = "arrival_time"` so that `drift run` lines its clock up ([`clock-sync.md`](clock-sync.md)).
`truth.json` lists every antenna's clock.
In Python, `SimConfig(clocks=(...))` takes one `SimClock` per antenna.

## How drift is worked out

An aircraft at the gate does not move, so its phase, gain and time difference between two antennas
should stay the same. For every window, each aircraft is compared with its own baseline (its first
`baseline_s` at rest), and the median over the aircraft is the drift. Newly stopped aircraft join
as long as at least `min_planes` known ones agree. Otherwise the baseline starts again, and `since`
in the JSON says when.

- Phase may turn by less than half a circle between two windows; a faster turn is misread.
- Use a fixed receiver gain. Automatic gain looks like gain drift.
- The result says that two antennas changed relative to each other, not which one.

To add a method, see the top of `backend/src/adsb_trust/drift/track.py`, then set `method`.
`method = "solve_offsets"` reports each antenna's own time and phase offset instead of drift, from
the antennas' positions and the parked aircraft's: [`offset-solver.md`](offset-solver.md).

## Measure only

```bash
uv run --project backend adsbt drift measure configs/drift.toml --out data/drift/measured.jsonl
```

readsb finds each message in the reference stream. The same samples are cut out of every stream and
compared. One line is written per message and stream, only for aircraft that were completely stopped:

| Field | Meaning |
|-------|---------|
| `t` | Seconds since the first sample |
| `stop` | Aircraft address and which of its stops |
| `phase_deg`, `gain_db`, `time_ns` | The stream compared with the reference |
| `coherence` | How alike the two copies are, 0 to 1; low means weak signal or two messages at once |

The values differ per aircraft because each one is in a different direction. What matters is whether
they change while the aircraft stands still.
