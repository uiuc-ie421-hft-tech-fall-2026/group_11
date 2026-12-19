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

## What one pair of antennas can tell

rx1 and rx2 are about 11 wavelengths apart, so the phase turns through about 22 full circles from
one end of the baseline to the other. One phase reading fits many directions, so a pair cannot
draw a single bearing line. It can check a claimed position: that position predicts one reading,
and a transmitter somewhere else rarely keeps matching as its fake aircraft moves. A third antenna,
off the line or higher up, removes most of the ambiguity. Details and open questions:
`.planning/phases/16-antenna-geometry/16-CONTEXT.md`.
