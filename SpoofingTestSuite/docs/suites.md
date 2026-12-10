# Suites and the leakage probe

A **suite** is a named set of scenarios that detectors are scored on. It is described by a
TOML file in `configs/suites/` and built with:

```
spoofsuite suite build configs/suites/ci-mini.toml --out suites/ci-mini
spoofsuite suite list suites/ci-mini
spoofsuite leakage-probe suites/ci-mini --out suites/ci-mini/leakage.json
```

## Suite config

- `[[bases]]`: the traffic scenarios are built on, either a recording folder or a synth
  config plus seed, each in one split (`dev` or `test`). `events` picks benign events
  (`[]` for clean traffic).
- `[[groups]]`: `kind` (`attack`, `clean`, `hard_negative`), which bases, which attack
  specs, optional `tiers` and `sweep` (a parameter grid), and `seeds`.
- `[test_rf]`: attacker RF parameters used for test-split attacks instead of the dev ones.

Split rules, enforced by `spoofsuite suite build` (PITFALLS.md Pitfall 15): a base belongs to
one split; no attack seed or synthetic base seed is shared between dev and test; test
attacks use different RF parameters. Tune detectors on dev, report on test.

The build writes one scenario folder per plan plus `suite.json` (bases with manifest
hashes, scenarios with input and output hashes, counts, and a `skipped` list with the
reason for each attack a base could not express). Rebuilding skips scenarios whose inputs
did not change.

| Suite | Scenarios | Purpose |
|-------|-----------|---------|
| `ci-mini` | 32 on 10-minute traffic | built in CI for the leakage probe |
| `core-v1` | 239 on 20-minute traffic, all tiers, magnitude sweeps | the main evaluation suite |

## Leakage probe

Question: could a detector tell injected messages apart from real ones by *how the
injector writes data* instead of by how spoofs behave? If so, every score on the suite
would be inflated.

The probe groups messages by scenario, aircraft, message kind and injected-or-not, cuts
the groups into chunks of 20 messages, and computes artifact features: which fields are
present, how many decimals numbers have, the fractional part of timestamps, and (for
ghost and replay, where the injector chooses timing) message rate and gaps. A
gradient-boosted classifier is trained with folds split by scenario, and the AUROC
(averaged over 3 runs) is reported per attack type. For path shift and drift only the
values the injector wrote are tested, because everything else is the real aircraft's.

- Gate: every attack type at or below **0.60** (0.5 is a coin flip).
- Positive control: a deliberately leaky copy of the ghost scenarios (positions rounded to
  2 decimals, times to whole seconds) must score at least **0.90**, which shows the probe
  can find leaks.
- An attack type with fewer than 5 attacked aircraft is reported as `insufficient`.

The probe already caught and led to fixes for three real giveaways during development:
fields flickering on and off message by message on injected aircraft, integrity fields
dropped twice, and drifted speeds written with a decimal place real data does not have.

Sources: sources.toml S15 (scikit-learn), S16 (leakage), S22 (ROC analysis);
02-CONTEXT.md D-49..D-53.
