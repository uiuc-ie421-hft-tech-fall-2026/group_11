# Scenario folders and the answer key

A **scenario** is a recording with spoofs injected into it, plus an answer key that lists
every message the injector added or changed. Detectors only ever read the recording part;
the answer key lives in a separate `truth/` folder that the scorer reads.

```
<scenario>/
  obs.jsonl          recording: one Observation per line (docs/recording-format.md)
  manifest.json      recording manifest (counts, source, receiver, capabilities)
  scenario.json      ScenarioManifest: name, split, kind, tags, seed, specs, file hashes
  truth/
    labels.jsonl     one LabelRow per injected or modified message
    truth.json       Truth: one AttackTruth per attack, benign events, exposure
```

Schemas: `docs/schema/labels.v1.json`, `truth.v1.json`, `scenario.v1.json` (generated
from `backend/src/spoof_suite/labels/models.py` by `spoofsuite schema export`).

## labels.jsonl

Sorted by `id`. A message id that does not appear here is legit.

| Field | Meaning |
|-------|---------|
| `id` | Observation id in this scenario's `obs.jsonl` |
| `attack_id` | Which attack made it (`{type}-{sha8}`, `.{i}` for one part of a multi-aircraft attack) |
| `action` | `injected` (a new message) or `modified` (a real message with changed values) |
| `changed`, `orig`, `src_id` | Modified rows only: which fields changed, their original values, and the id in the source recording |
| `stream` | `"spoof"` on duplicate-ICAO clone messages, which share the real aircraft's address |
| `offset` | Size of the change at this message, in the attack's unit (metres, feet, knots, degrees) |

## truth.json

- `attacks`: per attack its `type`, `tier` (T0-T3), `icao` it carries, `target_icao`
  (the real aircraft it attacks, if any), `t_onset`/`t_end`, `magnitude`, `rf_model`,
  `params`, `cite` (sources), `n_messages`, and `passes_speed_gate` (whether dump1090's
  position speed check would let it through, sources.toml S11).
- `benign_events`: unusual but legitimate events (sharp turns, go-arounds, dropouts,
  integrity dips, close pairs) from the simulator. A detector that alarms on these is
  making false positives; scenarios with them have kind `hard_negative`.
- `exposure`: how much benign traffic the scenario has (aircraft-seconds, messages), the
  denominator for false-positive rates.

`check_consistency` (run by `read_answer_key`) verifies that labels are sorted and unique,
that every label points at a known attack, and that the counts match.

## Reproducibility

The same recording, specs and seed give byte-identical files (sorted JSON keys, gzip with
`mtime=0`, seeded random streams per attack, no wall clock). `scenario.json` stores the
sha256 of every file so a scorer can check it has the right version.

Sources: 02-CONTEXT.md D-30..D-38; labeling scheme after the Mendeley ADS-B injection
dataset (sources.toml S4); attack taxonomy S1, S2.
