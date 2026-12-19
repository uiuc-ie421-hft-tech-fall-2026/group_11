---
phase: 16-antenna-geometry
plan: 01
requirements: [GEO-01]
completed: 2026-12-19
---

# Plan 16-01 summary: every message measured, with its aircraft's position

## Built

- `drift/measure.py`: `messages(..., everything=True)` measures every intact DF11 and DF17
  message, not only those of parked aircraft. The default is unchanged.
- `geometry/positions.py`: decodes airborne and surface positions from CPR pairs, and gives every
  other message a position interpolated between the positions before and after it (at most 10 s
  apart in the air, 60 s on the ground). Memory is bounded: a message waits at most that long.
- `geometry/frame.py`: WGS84 east-north-up frame and the plane-wave phase model
  `360 * b.u / wavelength + offset`.
- `geometry/simulate.py`: antennas at known offsets hearing made-up aircraft (DE02xx, SYN2xx), each
  burst delayed and turned by its exact path length. Used now to check the measurement, and in
  16-02 to check the fit.
- `adsbt geometry sim` and `adsbt geometry measure` (one JSON line per message and stream; unknown
  values left out). Docs: `docs/geometry.md`.

## Checked

- Simulator, 4 aircraft, 10 s: every burst measured; the measured phase follows the plane-wave
  model to 0.4 deg (standard deviation), worst 1.3 deg on a 15 s run. This also fixes the sign:
  the antenna nearer the aircraft leads in phase.
- Two runs give byte-identical output.
- Real recording (`configs/drift.toml`, 1171 s, rx2 against rx1):

| | |
|---|---|
| Speed | 7.9x real time, 250 MB memory (one laptop core) |
| Messages decoded / with an aircraft address (DF11, DF17) | 464,030 / 237,522 |
| Rows (a usable comparison) | 236,776 from 226 aircraft |
| With a position | 90% (22% decoded from the message itself, the rest interpolated) |
| Coherence >= 0.9 | 28% overall; 33% airborne, 11% on the ground |
| Median coherence | 0.83 airborne, 0.68 on the ground |

- Is the real phase a property of the direction? For coherent airborne messages of the same
  aircraft less than 1 s apart, the phase changes by a median of 5.8 deg (90th percentile
  18.9 deg), against 88 deg when messages are paired at random. So it is stable and follows the
  aircraft, which the fit in 16-02 needs.

## Notes for 16-02

- Ground messages are much less coherent, as the professor expected from reflections near the
  ground. Weight by coherence and use a robust loss; airborne aircraft carry most of the fit.
- Messages without an aircraft address (DF4, 5, 20, 21 replies) are not measured: their address
  is mixed into the parity and needs the decoder's list of known aircraft to recover.
- The site position is still the rounded O'Hare point; the fit should allow for it until the
  professor sends the antenna positions.
