# Detector plugin contract (API 1.0.0)

A **detector** is one spoofing-detection method (in Phase 4, a published method from a
paper) packaged so the test suite can run it and grade it, and the live globe can show it.
Every detector follows the same small contract, so they can be swapped and compared fairly.

Import only from `spoof_suite.plugin_api` (the import rules in CI enforce that the plugin API
does not depend on file readers or converters).

## The three things a detector implements

```python
class MyDetector:
    meta: ClassVar[DetectorMeta] = DetectorMeta(...)        # who I am and what I need
    def reset(self, ctx: RunContext) -> None: ...            # forget everything, start fresh
    def update(self, obs: Observation, track: TrackView) -> Verdict | None: ...  # judge
```

* **`meta`** declares the name, version, the **capabilities** it requires (for example
  `position`, `rssi`, `raw_frames`), the **reason codes** it may emit, default parameters,
  the alert threshold, and (from Phase 4) the citation of the paper it implements.
* **`reset(ctx)`** is called before every scenario and whenever a replay loops or seeks.
  Drop all per-aircraft state here.
* **`update(obs, track)`** is called once per observation. Return a `Verdict`, or `None` to
  say "my opinion of this aircraft has not changed".

## What a detector receives

| Input | What it is |
|-------|------------|
| `Observation` | One message in the canonical format (`docs/recording-format.md`). |
| `TrackView` | Read-only summary of the aircraft so far: `track_id`, `icao`, `latest(field)` (value and when it was seen), `positions()` (recent fixes). Today `track_id` equals the ICAO address; later a tracker may split one address into two tracks when two transmitters share it, without changing this interface. |
| `RunContext` (at reset) | Receiver location (or `None` if unknown), the data's capabilities, a **seeded** random generator, and the parameters for this run. |

A detector gets **no clock and no answer key**. Time comes only from `obs.t`, so the same
detector gives the same results live, in replay, and in batch tests. Using `time.time()` or
unseeded randomness would make scores unrepeatable.

## What a detector answers: the Verdict

| Field | Meaning |
|-------|---------|
| `detector`, `icao`, `track_id`, `t`, `obs_id` | Who is judging what, at which event time, because of which observation. |
| `score` | **Trust**, from 1.0 (fully trusted) to 0.0 (certainly spoofed). Present only when `status` is `ok`. |
| `status` | `ok`: a real opinion. `warming`: not enough data yet (e.g. first message of a track). `na`: the data lacks something this detector needs (e.g. no signal strength on an SBS feed). `error`: the detector failed. Only `ok` ever counts; the other three are never treated as "passed". |
| `reasons` | Why. Each `Reason` has a `code` declared in `meta.reason_codes` (UPPER_SNAKE, e.g. `POSITION_JUMP`), a `severity` 0..1, a one-sentence `message` a person can read ("Position jumped 38 km in 1 s"), and `evidence`: the numbers behind it, as flat JSON values with units in the names (`{"distance_km": 38.0, "dt_s": 1.0}`). |

The detector does not decide when to raise an alert. A shared alert policy (Phase 3)
applies the same threshold and hysteresis to every detector, so comparisons are fair.

The host checks every verdict (`validate_verdict`): score in range and only with `ok`,
declared reason codes, severity in range, JSON-scalar evidence. The JSON Schema is
`docs/schema/verdict.v1.json`.

## Versioning

`API_VERSION = "1.0.0"`. A detector built for a different **major** version is refused.
Breaking changes (renaming or removing a field, changing what `score` means, changing method
signatures) need a major bump. Adding an optional field is a minor bump.

## Walk-through: `backend/examples/minimal_detector.py`

The example flags an aircraft reporting an impossible altitude (below -1500 ft):

1. `meta` requires `position` and declares one reason code, `ALT_NEGATIVE`.
2. `reset` clears the set of tracks seen and reads `min_alt_ft` from the run parameters.
3. `update` answers `warming` for a track's first observation, then `ok` with score 0.0 and
   an `ALT_NEGATIVE` reason if the altitude is too low, otherwise `ok` with score 1.0.
4. The last line, `_check: type[Detector] = MinimalDetector`, makes mypy prove the class
   matches the contract. CI runs `mypy --strict` on it.

Copy it, rename it, and replace the logic in `update`.

## Mock detector

`spoof_suite.plugin_api.mock.MockDetector` produces fake but valid verdicts (all four
statuses, three reason codes, scores across the range) that depend only on the data and a
seed. `spoofsuite mock-verdicts RECORDING --out FILE` writes its stream;
`fixtures/verdicts/hesperus_testtxt.mock.verdicts.jsonl` is the committed one for `test.txt`.
The live globe work (Phase 5) uses it before real detectors exist.
