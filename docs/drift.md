# Calibration drift

Are our antennas still behaving the way they did a few minutes ago? Every stream is compared with
one reference stream. Only drift is reported; the IQ is never changed.

## Configure the streams

`configs/drift.toml` lists one `[[stream]]` per antenna, and which one is the reference. Each
`source` is an IQ source file in the same format as `configs/iq-source.toml`:

| Want | Change |
|------|--------|
| Another antenna | Add a `[[stream]]` block and a source file |
| A recording inside a `.tar.gz` | `path` is the archive, `member` the file in it; it is not unpacked to disk |
| Live over the network | `kind = "tcp"` in the source file |
| Both inputs of one Pluto+ | `kind = "pluto"`, `channels = 2`, and two streams with `channel = 0` and `1` (not yet tried on hardware) |

All streams must be 2.4 MS/s and start at the same sample (`offset_samples` skips ahead if one does
not). Streams are compared only within one `sync_group`: they must share a clock and an oscillator,
otherwise their phase differs by an arbitrary, changing amount.

## Try it without a radio

```bash
uv run --project backend adsbt drift sim data/drift/demo --phase 30 --gain 0.5 --time 20
```

This writes IQ from two made-up antennas that hear the same parked aircraft. The second one drifts
by 30 degrees, 0.5 dB and 20 ns per minute (`truth.json`).
