# Synthetic baseline traffic (`spoofsuite synth`)

Group 10's `test.txt` (the only real recording we have) is about 9 seconds long, far too
short to hide attacks in. Until the professor's receiver feed is recorded, scenarios are
built on simulated benign traffic that copies the field statistics of the real data.
Every simulated recording is marked `src: "sim"` and `source.format: "sim"` so results on
it are never mistaken for real-world performance.

```
spoofsuite profile fixtures/recordings/hesperus_testtxt --out fixtures/profiles/hesperus_testtxt.profile.json
spoofsuite synth configs/synth/chicago-20min.toml --seed 1 --out /tmp/base
```

## What is copied from real data (the field profile)

`sim/profile.py` measures a recording and stores the result as a **field profile**:
which combinations of version/NIC/NACp/NACv/SIL/category real aircraft send, which fields
each message kind carries, how many decimals each number is written with (including `t`),
speed and altitude pairs, callsign shapes, ICAO address blocks, the RSSI distribution and
a fitted RSSI-vs-distance law. The committed profile
`fixtures/profiles/hesperus_testtxt.profile.json` is measured from Group 10's `test.txt`
(Hesperus, UIUC Group 10: Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha
Yegappan; MIT license).

## What is simulated

- **Flights** (`sim/synth.py`, `sim/trajectory.py`): cruise traffic crossing the coverage
  circle, departures and arrivals at the configured airports (FAA NASR coordinates,
  sources.toml S21), standard-rate turns (S12). Great-circle geometry from S20.
- **Messages** (`sim/emitter.py`): position and velocity about every 0.5 s,
  identification about every 5 s, status about every 2.5 s (S6, S7); positions are put on
  the CPR grid of the even/odd format they would be sent in (`sim/cpr.py`, S7, S19b).
  Reception gets less likely with distance; RSSI follows a log-distance path-loss law with
  shadowing (S10).
- **Benign events** (`sim/benign.py`): turn, steep turn, steep climb/descent, go-around,
  holding, dropout, edge of coverage, integrity dip (S14), close pair. They are recorded in
  `benign_events.json` and become the hard negatives of a suite.

## Configs

| Config | Duration | Aircraft in view | Used by |
|--------|----------|------------------|---------|
| `configs/synth/chicago-5min.toml` | 5 min | ~30 | quick experiments |
| `configs/synth/chicago-10min.toml` | 10 min | ~25 | `ci-mini` suite |
| `configs/synth/chicago-20min.toml` | 20 min | ~80 | `core-v1` suite |
| `configs/synth/chicago-30min.toml` | 30 min | ~80 | longer experiments |

The receiver (41.62 N, 87.99 W) is an estimate, the centroid of `test.txt` positions.
Replace it when the professor's receiver location is known.

Sources: sources.toml S6, S7, S10, S12, S14, S18 (Group 10), S19b, S20, S21.
