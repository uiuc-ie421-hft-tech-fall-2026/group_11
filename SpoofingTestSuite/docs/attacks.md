# Attacks (`spoofsuite inject`)

Five attack types, each a cited spec file in `configs/attacks/` and a class in
`backend/src/spoof_suite/injector/attacks/`. Every class carries `CITATIONS` and an
`ORIGIN` sentence; registering one without them fails.

```
spoofsuite inject /tmp/base --spec configs/attacks/ghost-t2.toml --seed 1 --out /tmp/scen
```

| Type | What happens | Spec examples | Sources |
|------|--------------|---------------|---------|
| `ghost` | Aircraft that do not exist appear (at the coverage edge or climbing out of an airport) | `ghost-t2` | S1, S2, S3, S4 |
| `path_shift` | A real aircraft's reported positions are moved by a fixed offset (optionally rotated) | `path-shift-2km-t1` | S1, S2, S4 |
| `drift` | Position, altitude, speed or heading is pushed a little further every message | `drift-paper-t2` (+82 ft per message, S5), `drift-position-20ms-t2` | S5, S4 |
| `replay` | A recorded track segment is sent again later, with its own or a new address | `replay-same-icao`, `replay-new-icao` | S2, S9 |
| `dup_icao` | A clone uses a real aircraft's address elsewhere while the real one keeps flying | `dup-icao-30km-t2` | S2, S9 |

## Tiers (how careful the attacker is)

| Tier | Attacker | Signal strength (rf_model) |
|------|----------|----------------------------|
| T0 | Naive: made-up integrity fields, velocity that does not match the path | `fixed` |
| T1 | Kinematically consistent (velocity matches the path) | `attacker_site` |
| T2 | Also copies real field statistics (identity combinations, formatting) | `attacker_site` |
| T3 | Also knows the receiver: RSSI follows the claimed distance | `distance_consistent` |

`attacker_site`: one ground transmitter, so each fake aircraft has one received level
(drawn from the real RSSI distribution, plus `power_offset_db`) plus noise; it cannot
follow the distance of the position it claims (S8, S9). T3 requires
`distance_consistent`.

## Rules every attack follows

- Seeded: one random stream per attack id (`rng.py`, S13); same inputs, same bytes.
- Written like real data: positions back on the CPR grid, numbers rounded to the host's
  decimals, field presence drawn once per aircraft from the field profile.
- Tracked: every injected or changed message is in `truth/labels.jsonl`
  (docs/answer-key.md). Whether dump1090's speed check would pass each attack is recorded
  (S11).
- Attacks a recording cannot express (duplicate ICAO needs per-message data, replay needs
  enough recording) fail with a reason instead of producing wrong data.
