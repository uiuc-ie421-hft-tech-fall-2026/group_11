# Does the signal come from where the aircraft says? (Phase 17)

A spoofer controls what a message says, not where its radio wave comes from. With the antennas
fitted (`docs/geometry.md`), every message's measured phase can be compared with the phase its
claimed position should give. A signal strength check is added: a transmitter near the antennas
claiming an aircraft far away is too loud.

## Run it

```bash
# 1. measure and fit the antennas (Phase 16)
PATH="$PWD/.tools/bin:$PATH" uv run --project backend adsbt geometry measure configs/drift.toml \
    --out data/geometry/measured.jsonl
uv run --project backend adsbt geometry fit data/geometry/measured.jsonl \
    --site 41.8789,-87.6359,180 --fit-site --out data/geometry/fit.json
# 2. choose the settings and measure false alarms and detection
uv run --project backend adsbt direction evaluate data/geometry/measured.jsonl \
    --fit data/geometry/fit.json --out data/direction/evaluate.json
# 3. a verdict for every aircraft every 10 s, with those settings
uv run --project backend adsbt direction check data/geometry/measured.jsonl \
    --fit data/geometry/fit.json --settings data/direction/evaluate.json --out data/direction/checks.jsonl
```

Each line of `checks.jsonl`: `t`, `icao`, `state` (`consistent`, `inconsistent`, `unknown`),
`messages`, `score` and `luck` (below).

## How it decides

- **Residual:** measured phase minus expected phase, per message.
- **Direction correction:** real antennas and the building turn the phase by an amount that depends
  on the direction. On our recording some directions were off by a steady 90-150 degrees. A smooth
  correction by azimuth and elevation is learned from honest aircraft; its size (none, or Fourier
  order 4, 8 or 12) is chosen by cross-validation. On the recording it brings the median error on
  held-out aircraft from 22 to 16 degrees.
- **Score:** the mean of cos(residual) over the last `window_s` seconds: about 1 for an honest
  aircraft, about 0 for a signal from elsewhere (the V-test from circular statistics). Below
  `min_score` is `inconsistent`. With fewer than 10 messages, or a claim nearer than
  `min_range_km`, it is `unknown`.
- **luck:** the V-test's chance that a signal from elsewhere scores this high. It assumes
  independent messages; a far-away fake whose direction hardly changes is much less independent
  than that, so treat `luck` as optimistic and use the measured rates below.
- **Strength:** received level against claimed distance, `level = p0 - 10 n log10(km)`, fitted to
  the data. Flagged when the median of the window is too far above the line.

## How well it works on our recording

No real attack is recorded (receive only), so fakes are made from real messages, keeping their
noise and reflections: the claim turned around the site by 2, 10 or 90 degrees (signal from
elsewhere), or the phase replaced by that of a transmitter on the ground 2 or 15 km away plus the
message's own real error. Settings are chosen on aircraft with odd addresses (false alarms per
check at most 1% or 5%), results are on the 66 aircraft with even addresses.

Share of aircraft flagged at least once within 120 s of their first message:

| | 1% false alarms per check | 5% per check |
|---|---|---|
| Honest aircraft (false alarms) | 8% | 19% |
| Claim turned 2 deg | 82% | 94% |
| Claim turned 10 deg | 51% | 79% |
| Claim turned 90 deg | 71% | 85% |
| Ground transmitter 2 km | 59% | 94% |
| Ground transmitter 15 km | 65% | 100% |
| Strength, loud fixed transmitter (95th percentile level) | 98% | 98% |
| Strength, typical level | 24% | 33% |

Per check (every 10 s), 2% of honest checks are flagged at the 1% setting, against 38-79% of fake
ones. By 300 s, 72-87% of fake aircraft are caught at the 1% setting. Full numbers:
`data/direction/evaluate.json`.

## What limits it

- **One pair of antennas, 14 wavelengths apart:** many directions give the same phase. A fake
  whose claimed direction lies on the same "cone" as its transmitter passes, until it moves off
  it. Far-away fakes move slowly across cones, so they take longer to catch. A third antenna
  (off the line, or higher up) would fix most of this.
- **Some honest aircraft do not match:** mostly near and low ones, where 100 m of position error
  already moves the phase by about 60 degrees, and reflections are worst. They cause the false
  alarms. Phase 18 combines this check with others and can require repeated flags.
- **A careful spoofer** who sends at the right strength for its claim passes the strength check
  (24-33% caught at a typical level); only the direction check stands in its way.
- One recording, 19.5 minutes, 117 usable aircraft; the settings will move with more data.
