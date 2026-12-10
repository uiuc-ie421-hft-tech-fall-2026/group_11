# Architecture Research

> Note (2026-12-10): the `legacy/` folder referenced below is now `group_10_project-main/`.

**Domain:** Testing framework for ADS-B spoofing-detection algorithms (pluggable detectors + labeled scenario datasets + batch/streaming test runner + metrics + globe visualization of any algorithm's output)
**Researched:** 2026-12-10
**Confidence:** MEDIUM-HIGH. Boundaries and schemas are derived from first-party code (`legacy/cesium_app`) and `PROJECT.md` (HIGH). Beast/SBS/pyModeS specifics are MEDIUM (community docs, one README). The raw-frame injector and the professor's feed format are LOW (unknown or unverified).

## Framing

The product is a **test bench for detection algorithms**, not a single detector. Spoof injection exists only to manufacture labeled test data. The five detectors named in `PROJECT.md` (Kalman plausibility, RSSI vs distance, CPR consistency, duplicate ICAO, NIC/NACp) become the **reference plugins** that prove the framework works. A "trust score" is simply the output contract every plugin satisfies, and the project's core value ("every aircraft carries a live trust score with reasons, proven against a labeled suite") is delivered by a built-in `ensemble` plugin that composes the others.

Five framework pillars, each a boundary below:

1. **Detector plugin interface** (algorithm under test, streaming, label-blind)
2. **Scenario / dataset layer** (recordings + injected labeled scenarios + suites)
3. **Test runner** (offline batch and live/replay streaming over the same pipeline)
4. **Metrics / report** (detection rate, FPR, time-to-detect, per-spoof-type, per-detector comparison)
5. **Globe visualization** (renders the output of whichever algorithm(s) the user selects, live or from a stored run)

## Headline Recommendations

1. **One Python backend library (`adsb_trust`), one pipeline, three drivers** (batch runner, streaming server `trustd`, unit tests). Do not build a separate Node relay plus a Python scorer: plugins would live only in the live path and eval would need a second harness that drifts from it.
2. **Plugins are streaming, event-time, label-blind.** Contract: `on_observation(obs, track_view) -> verdicts`. Batch evaluation is just streaming at full speed. Plugins never see wall-clock time or labels.
3. **Plugin output is generic:** a `Verdict` per (detector, track) with `score` in 0..1 (1 = trusted), `status`, and structured `reasons`. The framework, not the plugin, applies one alert policy (threshold + hysteresis) so algorithms are compared fairly.
4. **Scenario = recording + attack spec + seed -> (obs.jsonl, labels.jsonl, manifest)**, produced by an offline file transform. Live insertion is rejected; a "live spoof demo" is feedsim replaying a scenario file.
5. **Ground truth joins by (ICAO, time interval), never by framework track id**, so any algorithm (even one that ignores the framework tracker) is evaluable.
6. **The WebSocket carries verdicts for every enabled algorithm** (`verdicts` map per aircraft). The globe has an algorithm selector, so any plugin's output can be visualized live or from a stored run. Keep the legacy `{topic, data:{aircraft:[...]}}` envelope so `ws.js` keeps working.
7. **Canonical recording = `obs.jsonl`** (one message per line, event timestamp). Not aircraft.json snapshots and not raw Beast bytes. Wire formats exist only at the edges.

## What the Legacy Code Tells Us (integration constraints)

Verified by reading `legacy/cesium_app/src/{app.js,services/ws.js,dummy-dump1090-server.js,test.txt}`:

| Finding | Consequence |
|---------|-------------|
| `ws.js` accepts only `{topic:"aircraft", data:{aircraft:[...]}}`, hardcodes `ws://localhost:8080/ws`, sends `{type:"ping"}` on open. | New server serves `/ws` on 8080, answers `ping` with `{type:"pong"}`, keeps the `aircraft` envelope. Extra topics (`alert`, `session`, `truth`) are ignored by the current client, so rollout is additive. |
| `AircraftState.update()` timestamps samples with `Cesium.JulianDate.now()` (arrival wall-clock) and drops updates within 1 s of the last sample. | Replay at speed != 1, scrubbing and run viewing are impossible until samples use server event time (`data.now`). Required frontend change. |
| Staleness/fade uses wall-clock (`TIMEOUT_SECONDS=30`, `FADE_SECONDS=10`). | Breaks under replay speed/seek. Use `seen`/`seen_pos` from the data or a server `stale` flag. |
| Aircraft keyed by `hex.toUpperCase()`; Cesium entity id is the hex. | Duplicate-ICAO scenarios would overwrite each other on the globe. Wire needs `track_id` (e.g. `a6d88b#1`); client keys on it. |
| Colors hardcoded (CYAN path, YELLOW label, RED/YELLOW uncertainty); `requestRenderMode: true`. | Verdict-driven styling hook per aircraft plus explicit `requestRender()` on change. |
| `coneEntity` literal declares `orientation` twice; the second is a `CallbackProperty` referencing undefined `planeData`, `key`, `rec` (throws, caught, returns IDENTITY). | Latent bug; fix or delete while extracting `AircraftState`. Do not copy. |
| `dummy-dump1090-server.js`: per-client cursor, 20 aircraft per 750 ms, loops forever. | New server broadcasts one shared stream. Looping creates teleports at the boundary (Anti-Pattern 8). |
| `test.txt`: 1627 aircraft.json-style records, 204 unique ICAOs (~8 snapshots each), **no timestamp field**, double-JSON-encoded lines; only 741 records have `lat/lon`. Has `rssi`, `nic`, `nac_p`, `sil`, `seen`, `seen_pos`, `messages`; `dlat/dlon/ELU` are Hesperus extras. | Usable as a decoded-level fixture only with synthetic timestamps by sweep order. No raw frames (no CPR) and no duplicate ICAOs visible (one row per ICAO). |

## Standard Architecture

### System Overview

```
┌───────────────────────────────────────────────────────────────────────────────────────────┐
│ DATASET LAYER  (offline, file-based, deterministic)                                       │
│  capture (dump1090 TCP -> recording)   convert (test.txt -> recording)                    │
│  recordings/real/*.obs.jsonl.gz  --inject(attack spec + seed)-->  scenario dir            │
│  scenario = obs.jsonl.gz + labels.jsonl.gz + manifest.json     suite = list of scenarios  │
│  (injector imports NOTHING from detectors/scoring)           (dev/test split, hard negs)  │
└──────────────┬────────────────────────────────────────────────────────────┬───────────────┘
               │ obs stream (label-blind)                                   │ labels (sidecar)
               ▼                                                            │
┌──────────────────────────────────────────────┐                            │
│ INPUT ADAPTERS                               │                            │
│  file_replay | tcp_beast | tcp_sbs | ajson   │ <── feedsim (fake dump1090 TCP server,
│  -> decode -> Observation (one type)         │      serves a scenario as SBS/Beast bytes)
└──────────────┬───────────────────────────────┘                            │
               ▼                                                            │
┌───────────────────────────────────────────────────────────────┐           │
│ FRAMEWORK CORE  Pipeline (sync library, event-time only)      │           │
│  Tracker (icao -> track_id, dup splitting, TrackView)         │           │
│  Plugin host: runs N detectors on every observation           │           │
│     ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────┐   │           │
│     │ kalman   │ │ rssi_dist│ │ cpr ...  │ │ ensemble(*)  │   │  (*) composes child plugins
│     └────┬─────┘ └────┬─────┘ └────┬─────┘ └──────┬───────┘   │           │
│          └────────────┴──── Verdicts (generic) ────┘           │           │
│  Alert policy (threshold + hysteresis, same for every plugin)  │           │
└──────────────┬────────────────────────────────────────────────┘           │
               │ events: VerdictUpdate, Alert                               │
     ┌─────────┴───────────────┐                                            │
     ▼                         ▼                                            ▼
┌──────────────────┐   ┌───────────────────────────────┐   ┌─────────────────────────────┐
│ STREAMING DRIVER │   │ BATCH DRIVER (test runner)    │   │ EVALUATOR                   │
│ trustd: asyncio, │   │ run matrix: detectors x       │   │ matcher: alerts vs labels   │
│ 1 Hz snapshots,  │   │ scenarios, as fast as possible│──▶│ by (icao, time interval)    │
│ WS hub, frame log│   │ writes data/runs/<id>/        │   │ metrics + report (json/md/  │
└────────┬─────────┘   └──────────────┬────────────────┘   │ csv/html), ROC/PR sweeps    │
         │ WS: session, aircraft{verdicts}, alert, truth    └──────────────┬──────────────┘
         ▼                                                                │ run dir
┌───────────────────────────────────────────────────────────────────────▼───────────────────┐
│ GLOBE (web/, Vite + Cesium)  live mode  |  run-viewer mode (stored frames + truth overlay) │
│  algorithm selector, color by selected verdict, alerts panel, reasons/evidence, scrub bar  │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

Dependency rule (enforce with an import-linter check in CI): `schema <- recording <- {adapters, feedsim, injector}` and `schema <- plugin_api <- {detectors, tracking} <- pipeline <- {server, runner} ; evaluator <- {schema, recording}` (the evaluator reads run output and labels, and never imports detector code). **The injector must never import detectors or the pipeline**, and **detectors must never import recording/labels**. Independent attack generation and label-blind algorithms are what make the evaluation credible.

### Component Responsibilities

| Component | Responsibility | Owns | Does NOT do |
|-----------|----------------|------|-------------|
| Plugin API (`plugin_api`) | The contract a detector implements: metadata, `on_observation`, `on_tick`, `Verdict`, `Reason`, `TrackView`, `RunContext`. Plus a conformance test kit. | Interface + types | Any algorithm |
| Detector plugins (`detectors/`, external) | Algorithms under test. Reference set: `kalman`, `rssi_dist`, `cpr`, `dup_icao`, `integrity`, `ensemble`; plus trivial baselines `always_trust`, `random` for harness sanity. | Own per-track state | Alerting policy, I/O, labels |
| Tracker | Associates observations to tracks (`track_id`), splits a second track when one ICAO yields inconsistent concurrent streams, supplies read-only `TrackView` (latest merged state + short history ring buffer). Shared service; plugins may ignore it. | Identity, last-known state | Judging plausibility |
| Plugin host | Instantiates detectors with params, feeds each every observation (filtered by declared `needs`), calls `on_tick`, collects verdicts, enforces output validity (score range, finite), isolates exceptions per plugin (a crashing plugin becomes `status: error`, others continue). | Fan-out, isolation | Algorithm logic |
| Alert policy | One definition for all plugins: raise when score < threshold, clear after score > clear-threshold for N seconds of event time. Threshold per plugin: declared default, overridable in run config. | Alert events | Score computation |
| Input adapters | Connect (TCP/UDP/file), reconnect with backoff, frame, decode (Beast via pyModeS, SBS 22-field CSV, legacy ajson), emit `Observation`, declare capabilities. | Wire -> Observation | Detection |
| `feedsim` | Fake dump1090: serves a scenario/recording as SBS and/or Beast on configurable ports at original pacing x `--speed`, shared stream, multiple clients; on end-of-file or loop, closes connections (feed reset). | Wire encoders, pacing | Labels, scoring |
| `inject` | Offline: recording + attack spec + seed -> scenario (obs + labels + manifest). | Attack models, RF model, raw-frame encoder (later) | Detection, any network I/O |
| Scenario/Suite registry | Resolves names to scenario dirs; validates manifests; lists suites (dev/test split). Materializes scenarios on demand from (source hash, spec, seed). | Dataset lookup | Running anything |
| Test runner | Expands a run spec (detectors x suites) into jobs; fresh plugin instance per (detector, scenario); batch mode drives `Pipeline` directly; stream mode drives it through feedsim + `trustd` for parity and demo. Writes the run directory. | Orchestration | Metrics math |
| Evaluator | Matches alerts/verdicts to labels, computes metrics, writes report. | Metric definitions | Detection logic |
| `trustd` (streaming server) | asyncio driver: live sockets or scenario replay -> Pipeline -> 1 Hz snapshots -> WS hub; frame log writer; replay controller. | Network, publishing | Algorithms |
| `web` | Algorithm selector, color by selected verdict, alerts panel, reasons/evidence detail, replay/run viewer, truth overlay. | UI state | Scoring (never computes trust) |

### Source capability model (drives plugin `needs` and graceful degradation)

The professor's protocol is unknown (SBS 30003 vs Beast 30005; TCP vs UDP). Data richness differs sharply:

| Capability | Beast 30005 | SBS 30003 | aircraft.json / `test.txt` |
|------------|:-----------:|:---------:|:--------------------------:|
| Position (decoded) | yes (pyModeS) | yes (already CPR-decoded) | yes |
| Raw odd/even CPR frames | **yes** | no | no |
| Per-message view (dup ICAO visible) | **yes** | yes | no (one row per ICAO) |
| RSSI | yes (signal byte) | no | yes |
| NIC / NACp / SIL | yes (TC position + TC 31) | no | yes |
| Message timestamp | 12 MHz counter (relative) | gen date/time (ms) | none (`seen` only) |

Each plugin declares `needs: set[Capability]`. If the source lacks one, the host skips the plugin for that run and reports it as `status: na` (never as a pass). `session.capabilities` tells the UI, so it shows "RSSI check unavailable" rather than a false all-clear. **Beast is the only source that supports every reference detector**; treat it as the target format.

## Recommended Project Structure

```
group-11-adsb-spoofing/
├── legacy/                      # read-only reference; commit as baseline BEFORE any move
├── web/                         # git mv from legacy/cesium_app
│   └── src/
│       ├── app.js               # wiring only
│       ├── aircraft/            # AircraftManager, AircraftState (extracted)
│       ├── trust/               # colorRamp.js, verdictStyle.js, reasonText.js
│       ├── services/ws.js       # reconnect, topic dispatch, control sends
│       └── ui/                  # algorithmSelector, alertsPanel, detailPanel, replayBar, runPicker
├── backend/                     # pyproject.toml, package adsb_trust (Python >= 3.11)
│   ├── src/adsb_trust/
│   │   ├── schema/              # Observation, Verdict, Reason, Alert, WS frames, label types
│   │   ├── plugin_api/          # Detector Protocol, DetectorMeta, TrackView, RunContext, testkit
│   │   ├── recording/           # obs/labels/verdicts/frames jsonl readers+writers, manifests
│   │   ├── scenarios/           # registry, suite loader, materialize()
│   │   ├── injector/            # attacks/ (ghost, path_shift, replay_track, dup_icao), rf_model, encode (later)
│   │   ├── adapters/            # file_replay, tcp_beast, tcp_sbs, ajson_legacy
│   │   ├── decode/              # beast framing, sbs parse, pyModeS glue
│   │   ├── feedsim/             # fake dump1090 TCP server + wire encoders
│   │   ├── tracking/            # TrackTable, association, dup-ICAO splitting
│   │   ├── detectors/           # builtin reference plugins + baselines
│   │   ├── pipeline/            # host, alert_policy, Pipeline.feed()
│   │   ├── runner/              # run spec, batch driver, stream driver, run dir writer
│   │   ├── evaluator/           # matcher, metrics, curves, report (md/html/csv/json)
│   │   ├── server/              # trustd, ws_hub, publisher, replay controller, run viewer
│   │   └── cli.py               # `adsbt` entry: capture|convert|inject|feedsim|run|report|serve
│   └── tests/                   # per-plugin unit, wire round-trips, batch/stream parity, schema conformance, metric math
├── configs/
│   ├── receiver.toml            # receiver lat/lon/alt + source host/port/protocol (single switch to the real feed)
│   ├── attacks/*.yaml           # committed attack specs (type, params, rf_model, seed)
│   ├── suites/*.yaml            # suite definitions: scenarios, dev/test split, hard negatives
│   └── runs/*.yaml              # run specs: detectors (+params, thresholds) x suites
├── fixtures/                    # tiny committed samples for tests/CI
├── data/                        # gitignored except READMEs and manifests
│   ├── recordings/real/         # <name>.obs.jsonl.gz + <name>.meta.json
│   ├── scenarios/<suite>/<scenario>/   # obs.jsonl.gz, labels.jsonl.gz, manifest.json
│   └── runs/<run_id>/           # run.json, verdicts/, alerts.jsonl, metrics.json, report.md|html, frames/
└── docs/schema/                 # exported JSON Schemas (obs, labels, verdicts, ws frames)
```

### Structure Rationale

- **`plugin_api/` is its own package-level boundary.** A teammate writing an algorithm imports only `plugin_api` + `schema`; nothing else is public API. That is what makes the framework usable by people who did not write it.
- **One backend package, one CLI (`adsbt`).** Shared schema, no cross-package versioning. pyModeS v3 requires Python 3.11+ (project README).
- **Recordings under `data/`, derived scenarios regenerated not committed.** A scenario is fully determined by (source recording sha256, attack spec, seed) recorded in `manifest.json`; only `fixtures/` is committed so CI runs anywhere. Large real captures stay gitignored with a committed `data/README` and `meta.json` (provenance, checksum).
- **`web/` promoted from `legacy/cesium_app`.** `legacy/` is currently untracked; commit it untouched as a baseline, then `git mv`. Needs user confirmation (Open Questions).

## Pillar 1: Detector Plugin Interface

Streaming, in-process Python, label-blind, event-time. Batch is streaming at full speed, so a plugin is written once.

```python
# adsb_trust/plugin_api  (the only module plugin authors import, plus schema types)
@dataclass(frozen=True)
class DetectorMeta:
    name: str                          # "kalman"
    version: str                       # recorded in every run manifest
    needs: frozenset[str]              # {"position","rssi","raw_cpr","integrity","per_message"}
    params: Mapping[str, Any]          # defaults; overridable in run spec
    reason_codes: Mapping[str, str]    # code -> one-line description (drives UI legend + report columns)
    default_threshold: float = 0.5     # alert if score < threshold (policy applies it, not the plugin)

class Detector(Protocol):
    meta: ClassVar[DetectorMeta]
    def __init__(self, params: Mapping[str, Any], ctx: RunContext) -> None: ...
    def on_observation(self, obs: Observation, track: TrackView) -> Iterable[Verdict]: ...
    def on_tick(self, now: float) -> Iterable[Verdict]: ...      # optional: decay, expiry
    def close(self) -> None: ...                                  # optional

@dataclass(frozen=True)
class Verdict:
    icao: str
    track_id: str
    t: float                           # event time
    score: float | None                # 1.0 trusted .. 0.0 spoofed; None = no opinion
    status: Literal["ok", "warming", "na", "error"]
    reasons: tuple[Reason, ...] = ()
    obs_id: int | None = None          # optional: enables message-level metrics offline

@dataclass(frozen=True)
class Reason:
    code: str                          # must appear in meta.reason_codes
    text: str                          # human-readable, e.g. "Position jumped 38 km in 1 s"
    severity: float                    # 0..1
    evidence: Mapping[str, Any] = {}   # structured numbers for detail panel / report
```

`RunContext` provides: receiver location, source capabilities, a **seeded RNG**, and params. It deliberately provides **no clock and no label access**. `TrackView` is read-only: latest merged state (position, altitude, speed, callsign, rssi, nic/nac_p...) and a short history ring buffer; plugins keep their own state keyed by `track.track_id`.

Design rules:

- **Sparse verdicts.** A plugin emits a verdict only when its opinion changes (or `on_tick` decay requires); the host holds the latest verdict per (detector, track) and publishes snapshots from that. Offline runs record the change events (`verdicts/<scenario>/<detector>.jsonl`).
- **Score is continuous.** Binary algorithms emit 0.0/1.0. Continuous scores let the evaluator sweep thresholds (ROC/PR, AUC) in addition to reporting at the plugin's declared operating point.
- **Composition is a plugin, not a framework feature.** `ensemble` wraps child plugins and combines by penalty accumulation (`score = prod(1 - penalty_i)` over active findings, with exponential decay; `na`/`warming` children excluded, never counted as pass). A confidently failing child must not be diluted by passing ones.
- **Discovery:** Python entry points (group `adsb_trust.detectors`) for installed plugins, plus `--detector path/to/file.py:ClassName` for quick student algorithms. Referenced by name in run specs.
- **Conformance test kit** (`plugin_api.testkit`): runs a plugin twice on the same fixture and asserts identical verdicts (catches hidden wall-clock/random use), asserts score in range, verifies reset isolation and that every emitted reason code is declared in `meta`.
- **Fault isolation.** An exception inside a plugin marks that (detector, scenario) as `error` with the traceback in the run manifest; the run continues.
- **Out-of-process (non-Python) plugins** via a JSONL stdin/stdout bridge are a possible later extension, deferred unless a teammate needs another language (more moving parts, harder determinism).

## Pillar 2: Scenario / Dataset Layer

**Vocabulary**

| Term | Meaning |
|------|---------|
| Recording | Real (or converted/synthetic) `obs.jsonl.gz` + `meta.json` (receiver location, source, `synthetic_time` flag). Clean baseline traffic. |
| Attack spec | YAML: type, target selection, parameters, `rf_model`, seed. |
| Scenario | A recording transformed by 0..n attack specs. `obs.jsonl.gz` + `labels.jsonl.gz` + `manifest.json`. A scenario with zero attacks is a **clean/negative scenario** (FPR measurement). |
| Suite | Named list of scenarios with `split: dev|test` tags and tagged hard negatives (e.g. legit aircraft with NIC changes, TIS-B `~` addresses, MLAT, tight maneuvers, ground vehicles). |

**Formats**

Recording line (`obs.jsonl`), one per received message, ids monotonic within the file; labels key on `id`:

```json
{"v":1,"id":18211,"t":1733843000.123,"src":"beast","raw":"8d4840d6202cc371c32ce0576098","rssi":-24.3}
{"v":1,"id":18212,"t":1733843000.150,"src":"sbs","icao":"a6d88b","lat":41.99,"lon":-87.95,"alt_baro":5100,"gs":251,"track":172.7,"vr":-1024,"callsign":"RPA3455","squawk":"7231"}
{"v":1,"id":18213,"t":1733843000.2,"src":"ajson","icao":"a6d88b","lat":41.99,"lon":-87.95,"rssi":-31.1,"nic":8,"nac_p":10,"sil":3,"seen":0.2,"seen_pos":0.4}
```

Raw sources store `raw` hex + `rssi` (dBFS); decode is deterministic and redone on read, so recordings stay small and decoder upgrades do not invalidate them. `convert` turns `test.txt` into `src:"ajson"` lines, **assigning `t` by sweep index** (records come in sweeps of ~200 with a fixed delta, `synthetic_time: true` in `meta.json`); results on synthetic time are plumbing tests, not detector-quality evidence.

Labels (ground truth, sidecar only), two granularities, both required:

```json
{"id":900001,"label":"spoof","attack_id":"atk-007","type":"ghost","icao":"abc123"}
```
```json
{"attacks":[{"attack_id":"atk-007","type":"ghost","icao":"abc123","t_start":1733843100.0,"t_end":1733843400.0,
             "params":{"speed_kts":420,"rf_model":"fixed_rssi"}}],
 "source":{"file":"hou-20261201.obs.jsonl.gz","sha256":"..."},"seed":42,"injector_version":"0.1.0",
 "split":"dev","tags":["ghost","fixed_rssi"]}
```

- **Message-level labels** are mandatory for duplicate-ICAO attacks (legit and spoofed messages share an ICAO). Unlabeled ids are `legit`.
- **Attack-level intervals** drive detection rate and time-to-detect.
- `type` is an open enum: `ghost`, `path_shift`, `replay_track`, `dup_icao` first; new types add an `attacks/<type>.py` and an evaluator breakdown key automatically.

**Injection is offline.** `adsbt inject --in rec.obs.jsonl.gz --spec configs/attacks/ghost.yaml --seed 42 --out data/scenarios/dev/ghost-01/`. Attacks generate or mutate observations, merge by `t`, reassign ids (manifest keeps the old-to-new map), write labels. Same input + spec + seed = byte-identical output.

**Attack realism beats attack count.** Injected messages need an **attacker RF model**: a single attacker transmitter yields RSSI governed by its own location/power, not the faked position (the thing an RSSI detector should catch). Copying a legit aircraft's RSSI makes that detector unfireable. Make `rf_model` a labeled parameter and include evasive variants (`distance_consistent` RSSI, smooth physically plausible ghost paths) so detection rates are not flattering.

**Anti-overfitting split.** `dev` scenarios are for tuning thresholds; `test` scenarios use different seeds, different source recordings if possible, and different RF-model parameters. Reports always label which split a number comes from.

## Pillar 3: Test Runner

Two drivers over the same `Pipeline`:

| Mode | Command | Path | Purpose |
|------|---------|------|---------|
| **Batch** (offline) | `adsbt run configs/runs/dev.yaml` | scenario obs -> Pipeline (event-time, no sockets) -> run dir | Authoritative numbers; fast enough to tune in a loop; CI. |
| **Stream** (live/replay) | `adsbt run --mode stream --scenario ghost-01 --speed 5` or `adsbt serve --source tcp://host:port` | scenario -> feedsim (SBS/Beast bytes) -> adapter -> Pipeline -> `trustd` -> WS -> globe | Demo, real receiver, realism of decode/timing, and **batch/stream parity test**. |

Run spec (`configs/runs/*.yaml`):

```yaml
suite: dev
detectors:
  - {name: kalman,   params: {gate_sigma: 4.0}, threshold: 0.5}
  - {name: integrity}
  - {name: ensemble, params: {children: [kalman, integrity, rssi_dist, dup_icao]}}
  - {name: always_trust}      # baseline
grace_s: 30                   # detection window after attack end
```

Run directory (`data/runs/<run_id>/`):

```
run.json                       # detector names+versions+params, suite, scenario manifests' hashes, git sha, seeds, capabilities, errors
verdicts/<scenario>/<detector>.jsonl   # verdict change events
alerts/<scenario>/<detector>.jsonl     # raised/cleared events from the shared alert policy
frames/<scenario>.frames.jsonl.gz      # scored 1 Hz snapshots for ALL detectors (what the globe replays)
metrics.json                   # per detector x scenario x spoof type
report.md / report.html / metrics.csv
```

Execution semantics: a fresh plugin instance per (detector, scenario) (no cross-scenario state leakage); jobs are embarrassingly parallel (process pool); deterministic given the run spec (seeded RNG in `RunContext`); the runner records which plugins were skipped for missing capabilities.

**Parity rule:** one recording is run through batch and through feedsim->TCP->trustd at high speed; alert sets must match (modulo timestamp anchoring and SBS/Beast capability differences). This is the guard that "what the globe shows" equals "what the report measures".

## Pillar 4: Metrics / Report

Evaluation unit and join: **(ICAO, time interval)**, not framework `track_id`, so algorithms that ignore the shared tracker are still scored. An alert is attributed to an attack if `alert.icao == attack.icao` and the alert is active at some time in `[t_start, t_end + grace]`. For duplicate-ICAO scenarios, per-message labels decide which messages are spoofed; the alert is credited when the verdict's `obs_id` (if given) or time overlap falls in labeled spoof activity.

| Metric | Definition |
|--------|------------|
| Detection rate (per spoof type, per detector) | attacks with >= 1 attributed alert / total attacks of that type |
| Time-to-detect | first attributed alert time minus `t_start` (median, p90; misses excluded and counted separately) |
| False alerts per aircraft-hour | alerts not attributable to any attack, over legit aircraft exposure time; **computed on clean and hard-negative scenarios** |
| Message-level precision/recall | only when the plugin emits `obs_id`; optional second view |
| Threshold-free quality | ROC/PR and AUC from sweeping the threshold over per-track min-score (continuous scores), tp/fp defined as above |
| Detector attribution | which `reason.code`s fired on each detected attack (what actually caught it) |
| Ablation | for `ensemble`: rerun with each child removed; show contribution |
| Cost | wall-time per 1k observations (framework sanity, not a latency benchmark; latency benchmarking is Group 9's scope) |
| Coverage | scenarios/types where the plugin was `na`/`error` (never silently counted as pass) |

Report output: a comparison table (rows = detectors, columns = spoof types: detection rate and median TTD, plus FP/aircraft-hour), per-scenario drill-down, ROC/PR plots, and a header that states split (`dev`/`test`), suite hash, plugin versions, and whether the baseline used `synthetic_time` or synthetic baseline traffic. Include sample sizes and confidence intervals (Wilson interval for rates); with tens of attacks per type, point estimates alone mislead. Sanity requirement: `always_trust` must score 0% detection / 0 false alerts and `random` must land near chance, or the harness is broken.

## Pillar 5: Globe Visualization of Any Algorithm's Output

The WS protocol carries **all enabled algorithms' verdicts** per aircraft, so the UI renders any of them, or compares two. Same protocol serves live feeds, scenario replay and stored-run viewing; the only difference is `session.mode`.

All frames are `{"topic": <string>, "data": {...}}` with `data.v = 1`.

**`session`** (on connect and on any change):
```json
{"topic":"session","data":{"v":1,"mode":"live|replay|run","source":"beast://127.0.0.1:30005",
  "scenario":null,"run_id":null,"t_start":null,"t_end":null,"t_now":1733843001.0,"speed":1.0,"paused":false,
  "receiver":{"lat":40.11,"lon":-88.23,"alt_m":220},
  "capabilities":{"raw_cpr":true,"rssi":true,"integrity":true,"per_message":true},
  "detectors":[{"name":"kalman","version":"0.1.0","status":"on","threshold":0.5,
                "reason_codes":{"KALMAN_JUMP":"Position jump exceeds physical gate"}},
               {"name":"ensemble","status":"on","threshold":0.4,"reason_codes":{}}],
  "default_detector":"ensemble","truth_available":false}}
```

**`aircraft`** (full snapshot per tick; every frame is a keyframe so seek is trivial and the client never holds stale partial state):
```json
{"topic":"aircraft","data":{"v":1,"now":1733843001.0,"seq":812,"aircraft":[
  {"hex":"a6d88b","track_id":"a6d88b#0","flight":"RPA3455 ","lat":41.9995,"lon":-87.9548,
   "alt_baro":5100,"alt_geom":5100,"gs":251,"track":172.7,"geom_rate":-1024,
   "rssi":-31.1,"seen":0.2,"seen_pos":0.4,"messages":54,"nic":8,"nac_p":10,"sil":3,"squawk":"7231",
   "verdicts":{
     "kalman":  {"score":0.38,"status":"ok","alert":true,"since":1733842990.0,
                 "reasons":[{"code":"KALMAN_JUMP","severity":0.7,
                             "text":"Position jumped 38 km in 1.0 s (implied 74,000 kt)",
                             "evidence":{"jump_km":38.2,"dt_s":1.0,"implied_kt":74300}}]},
     "rssi_dist":{"score":1.0,"status":"ok","alert":false,"reasons":[]},
     "cpr":      {"score":null,"status":"na","alert":false,"reasons":[]},
     "ensemble": {"score":0.38,"status":"ok","alert":true,"reasons":[ /* merged from children */ ]}}}
]}}
```

- Legacy aircraft.json field names are preserved verbatim; `track_id` and `verdicts` are the only new keys. (There is deliberately no single `trust` key: "the" trust score is `verdicts[default_detector]`.)
- `alert` is the shared alert-policy state, not plugin-defined. `reasons` are included only when `score < 1` or `alert` is true, to cap payload size.
- `score` 1 = trusted. Color ramps must be colorblind-safe and paired with a non-color cue (outline/icon); `score: null` / `status: na|warming|error` renders as neutral grey, never green.

**`alert`**: `{"topic":"alert","data":{"v":1,"alert_id":"al-3321","kind":"raised|cleared","detector":"kalman","track_id":"a6d88b#0","hex":"a6d88b","t":...,"score":0.38,"reasons":[...]}}`. Raise at score < threshold, clear only after score > clear-threshold for >= 10 s of event time (configurable).

**`truth`** (opt-in, replay/run modes of labeled scenarios only): `{"topic":"truth","data":{"attacks":[...],"matches":[{"alert_id":"..","outcome":"TP|FP"},{"attack_id":"..","outcome":"FN"}]}}`. Lets the UI draw ground-truth badges and mark missed attacks / false alarms next to each algorithm's output. Never sent in live mode; never reaches a plugin.

**Client -> server**: `{"type":"ping"}` (existing); `replay.load {scenario|run_id}`, `replay.play`, `replay.pause`, `replay.seek {t}`, `replay.speed {x}`, `mode.live`.

**Frontend work required (additive, no rewrite):** extract `AircraftManager/AircraftState` from `app.js`; key by `track_id`; sample at `data.now` (not `JulianDate.now()`); remove wall-clock fade in favor of `seen`; algorithm selector driving entity color via `verdictStyle(verdicts[selected])`; alerts panel (click to focus); detail panel listing every algorithm's score and reasons for the focused aircraft; replay bar enabled when `mode != live`; optional side-by-side compare (two selectors).

## Architectural Patterns

### Pattern 1: One pipeline, three drivers

**What:** `Pipeline.feed(obs) -> list[Event]` is a synchronous library. Drivers: batch runner (loop over file), `trustd` (asyncio around sockets), unit tests.
**When to use:** Always; this is the central decision.
**Trade-offs:** Requires discipline (no wall-clock, no globals, no network in the core). In return, report numbers equal what the globe showed, and runs are deterministic.

```python
class Pipeline:
    def __init__(self, cfg, detectors): ...
    def feed(self, obs: Observation) -> list[Event]:
        track = self.tracks.associate(obs)
        verdicts = self.host.dispatch(obs, track)        # fan-out, capability filter, fault isolation
        return self.alerts.apply(verdicts, now=obs.t)    # shared policy -> VerdictUpdate | Alert

# batch driver                       # stream driver
for obs in read_obs(path):           async for obs in adapter:
    events += pipeline.feed(obs)         publisher.push(pipeline.feed(obs))
```

### Pattern 2: Pre-scored frame log doubles as the run viewer

**What:** The runner (and `trustd` when recording) writes every published `aircraft` frame, with all detectors' verdicts, to `frames/*.frames.jsonl.gz`. Replay and run viewing stream stored frames with play/pause/seek/speed; seek is a binary search on `now`; no plugin state needs rewinding.
**When to use:** Replay of live sessions, scenarios, and test runs (scrub through exactly what an algorithm did on a spoofed scenario).
**Trade-offs:** Shows scoring as produced at run time (re-run to refresh). Size is modest: about 30 aircraft x 0.5 KB x 3600 frames is roughly 54 MB/hour raw before gzip and before multiplying by detector count (estimate; measure on a real capture).

### Pattern 3: Ingest -> publish decoupling

**What:** Messages mutate in-memory state at wire rate; the publisher serializes full snapshots once per tick (1 Hz). The browser never sees per-message traffic.
**When to use:** Always (the legacy client already throttles to 1 sample/s/aircraft).
**Trade-offs:** Up to 1 s display latency; irrelevant for trust visualization.

### Pattern 4: Capability-gated plugins with explicit "no opinion"

**What:** Plugins declare `needs`; missing capability -> `na`, insufficient history -> `warming`; neither counts as pass in any combination or metric.
**When to use:** Always; it is what makes SBS-only, Beast, and aircraft.json sources all usable.
**Trade-offs:** More statuses to render; prevents false confidence.

## Data Flow

### Batch test flow

```
suite.yaml + run.yaml
   -> for (scenario, detector): fresh plugin instance
   -> read obs.jsonl.gz -> Pipeline.feed (event-time) -> verdict/alert events -> run dir
   -> evaluator: join alerts with labels.jsonl by (icao, interval) -> metrics.json -> report
   -> optional: frames/*.frames.jsonl.gz for the globe run viewer
```

### Live / stream flow

```
dump1090 :30005 (or feedsim serving a scenario) --TCP--> adapter -> decode -> Observation
  -> Tracker -> plugin host (N detectors) -> alert policy -> latest verdict per (detector, track)
  -> [tick 1 Hz] snapshot with verdicts map -> WS hub -> browser   (+ frame log writer)
browser: ws.js -> AircraftManager(track_id) -> verdictStyle(selected detector) ; alert topic -> alertsPanel
```

### Dataset flow

```
real capture/convert -> recording -> inject(spec, seed) -> scenario(obs, labels, manifest) -> suite
labels travel only: injector -> sidecar file -> evaluator / truth overlay  (never to adapters, tracker, plugins)
```

### Key Data Flows

1. **Detection path:** message -> observation -> track -> plugin verdicts -> alert policy -> snapshot -> color/alerts. Event-time deterministic at every step.
2. **Truth path (never merges with the detection path):** injector -> labels -> evaluator and replay-only `truth` topic.
3. **Provenance path:** `meta.json`, scenario `manifest.json`, `run.json` (hashes, seeds, versions, git sha) so every reported number is traceable and reproducible.

## Build Order (dependencies and rationale)

Dependency spine: **schema -> plugin API + recording format -> scenarios/injector -> batch runner + metrics (proved on trivial baselines) -> reference detectors under eval -> streaming path + globe -> trust UI/run viewer -> raw/CPR -> real feed.** Two tracks can run in parallel after phase 0.

| # | Phase | Deliverable / exit test | Why here |
|---|-------|--------------------------|----------|
| 0 | **Contracts + skeleton** | Repo layout; `schema/` and `plugin_api/` types; recording/labels/verdict formats and JSON Schemas; `convert` (test.txt -> obs.jsonl); fixture; WS protocol doc. Commit `legacy/` baseline, then move to `web/`. | Everything depends on these contracts; cheap to change now, costly later. |
| **Track A: framework** | | | |
| A1 | **Scenario layer + decoded-level injector** | `inject` for `ghost`, `path_shift`, `replay_track`, `dup_icao` with `rf_model`, labels, manifest, suites with dev/test split and clean/hard-negative scenarios. | The test bench needs labeled data before anything can be measured. |
| A2 | **Plugin host + batch runner + evaluator** | `Pipeline`, plugin host with fault isolation, alert policy, run dirs, metrics/report; baselines `always_trust`, `random`; metric-math unit tests (test-only oracle reading labels to validate the evaluator). | Proves the harness before real algorithms; baselines give sanity bounds. |
| A3 | **Reference detectors under eval** | `kalman`, `integrity` first (decoded data we have), then `rssi_dist`, `dup_icao`; each lands with a before/after table; `ensemble` combiner; plugin conformance kit and an authoring guide with one worked example. | Each detector is justified by numbers; tuning stays honest. |
| **Track B: live + globe** (starts after phase 0, parallel to A1-A2) | | | |
| B1 | **Pipe: feedsim -> trustd -> globe** | `feedsim` SBS (then Beast) from obs.jsonl; adapters, tracker, 1 Hz snapshots; `web` runs with no `dummy-dump1090-server.js`; AircraftManager extraction, event-time sampling, `track_id` keying; `--mock-verdicts` for UI work. | Proves transport and unblocks UI work independent of detector quality. |
| B2 | **Verdict UI** | Algorithm selector, color ramp + non-color cue, alerts panel, reasons/evidence detail, session/capabilities display. Needs A2 plugin host for real verdicts (mock before). | Delivers "globe shows any algorithm's output". |
| 4 | **Run viewer / replay** | Frame log writer, replay controller, `replay.*` messages, scrub bar, run picker, `truth` overlay with TP/FP/FN markers, compare view. Batch/stream parity test. | Needs stable frame format and run dirs (A2) plus the UI (B2). |
| 5 | **Raw / CPR path** | Beast framing + pyModeS decode, `cpr` detector, raw-frame injector (DF17 encode, CRC-24, CPR encode), Beast encoder in feedsim, raw recordings. | Highest uncertainty and depends on getting raw data; plugs into an existing runner and evaluator. **Request a real Beast capture on day 1.** |
| 6 | **Real feed hookup + hardening** | Flip `receiver.toml` to the professor's host/port/protocol; reconnect/backoff, backpressure, clock-skew handling, capability auto-detection; optional out-of-process plugin bridge. | Config change if earlier phases are right. |

**Fallback if no raw capture arrives:** synthesize a Beast baseline from `test.txt` positions via the injector's frame encoder, flag `synthetic_baseline: true`, never quote FPR from it.

## Scaling Considerations

The relevant axes are aircraft count, message rate and (new) the detector x scenario matrix size, not users.

| Scale | Architecture Adjustments |
|-------|--------------------------|
| ~30-200 aircraft, <1-2k msg/s, one browser | Single asyncio process, in-memory tracks, 1 Hz full snapshots. The whole live target. |
| Dozens of scenarios x several detectors | Batch runner with a process pool (one job per detector x scenario); results cached by hash of (scenario manifest, plugin version, params). |
| Multiple receivers | Out of scope; one `trustd` per receiver or a receiver-id field; no message bus. |

### Scaling Priorities

1. **First bottleneck:** per-message Python decode and Kalman updates at burst rates, multiplied by plugin count. Fix: capability/message-type filtering before dispatch, lazy decode, `multiprocessing`. Measure with feedsim `--speed 10` first (pyModeS v3 throughput not verified).
2. **Second bottleneck:** snapshot payload with N detectors' verdicts. Fix: omit reasons when score is 1, trim fields, gzip frame logs. Never go per-message to the browser.

## Anti-Patterns

### Anti-Pattern 1: Separate relay and scorer processes/languages
**What people do:** Node relay (reusing `ws`) plus a Python scorer over a queue or HTTP.
**Why it's wrong:** Plugins would only exist in the live path; the evaluator needs a second harness; two clocks, two decoders, drift.
**Do this instead:** One Python process around one pipeline library. Node stays in Vite tooling only.

### Anti-Pattern 2: Wall-clock time, or trust computed in the browser
**What people do:** `time.time()` for dt in a filter; compute "suspicious" in `app.js`.
**Why it's wrong:** Replay, scrubbing and batch eval give different answers than live (the legacy `JulianDate.now()` sampling already has this flaw).
**Do this instead:** Event time everywhere; the browser renders `verdicts`, never derives them.

### Anti-Pattern 3: aircraft.json snapshots as the canonical input
**What people do:** Poll or replay aircraft.json because the legacy demo does.
**Why it's wrong:** Merges duplicate ICAOs, drops raw CPR, no per-message timing; two reference detectors cannot work and the most important attack is invisible.
**Do this instead:** Per-message observations (Beast best, SBS degraded); aircraft.json only as a legacy fixture source.

### Anti-Pattern 4: Live insertion of spoofed traffic
**What people do:** Sit the injector in the TCP path and mix fakes into a real feed.
**Why it's wrong:** Not reproducible; labels fragile; eval cannot be rerun after a detector change.
**Do this instead:** Offline transform with seed and sidecar labels; replay the result through feedsim.

### Anti-Pattern 5: Label leakage and benchmark overfitting
**What people do:** Mark injected messages in-band (flag, special ICAO range, constant RSSI), let plugins read labels, tune on the same scenarios they report.
**Why it's wrong:** Algorithms learn the tag; numbers become meaningless. A fixed injected RSSI is itself a tell a tuned detector can latch onto.
**Do this instead:** Sidecar labels joined only in the evaluator; plugin API has no label access; vary RF parameters across scenarios; dev/test split with different seeds; report test-split numbers.

### Anti-Pattern 6: Averaging scores or counting missing data as pass
**What people do:** `score = mean(detector_scores)`; a plugin that cannot run returns 1.0.
**Why it's wrong:** One decisive failure is diluted; unavailable checks create false confidence (SBS has no RSSI).
**Do this instead:** Penalty accumulation in `ensemble`; explicit `na`/`warming`; metrics report coverage.

### Anti-Pattern 7: Per-plugin alert logic
**What people do:** Each algorithm decides when to "alert" with its own thresholds and debouncing.
**Why it's wrong:** Comparisons between algorithms become comparisons of alert policies.
**Do this instead:** Plugins output scores and reasons; the shared alert policy (with per-plugin threshold in the run spec) produces alerts, plus threshold-free AUC for fairness.

### Anti-Pattern 8: Keying the globe by ICAO, and looping with continuous timestamps
**What people do:** Keep `aircraft.get(hex)`; copy the legacy "loop forever" behavior into feedsim.
**Why it's wrong:** A duplicate-ICAO attack looks like one aircraft teleporting (hiding the attack); at a loop boundary every aircraft teleports back, triggering a self-inflicted false-positive storm.
**Do this instead:** `track_id` on the wire and in entity keys; on loop feedsim drops client connections (a realistic feed reset) and the adapter reconnects and resets the tracker. Evaluation never loops.

### Anti-Pattern 9: Per-message WebSocket pushes and partial deltas
**What people do:** Forward every message, or only changed fields.
**Why it's wrong:** Floods render loop; a dropped frame leaves stale state; seek gets complicated.
**Do this instead:** Full 1 Hz snapshots.

### Anti-Pattern 10: Infrastructure for a small problem
**What people do:** Redis/Kafka between stages, a track database, Docker orchestration, a plugin sandbox/RPC layer on day one.
**Why it's wrong:** One receiver, in-memory state; adds failure modes and slows iteration.
**Do this instead:** In-process queues, files for recordings, runs and frame logs; add a subprocess bridge only if a non-Python plugin is actually requested.

## Integration Points

### External Services

| Service | Integration Pattern | Notes |
|---------|---------------------|-------|
| dump1090(-fa)/readsb SBS 30003 | TCP client; 22-field CSV `MSG,<type>,...`; fields 5 hex, 7-8 gen date/time, 11 callsign, 12 alt, 13 gs, 14 track, 15 lat, 16 lon, 17 vrate, 18 squawk, 22 on-ground | Already CPR-decoded; no RSSI, no NIC/NACp. 30003 can be occupied by other software on the host (FlightAware forum reports); keep ports configurable. MEDIUM. |
| dump1090(-fa)/readsb Beast 30005 | TCP client; `0x1A` + type (`1` Mode-AC, `2` short 7 B, `3` long 14 B) + 6 B 12 MHz timestamp + 1 B signal + payload; literal `0x1A` in payload doubled | Richest source. Verify signal-byte to dBFS conversion against dump1090-fa source in phase research. 30004 is a Beast input in some builds. MEDIUM. |
| Raw/AVR 30002 | Not recommended | No RSSI/timestamp unless the `@` MLAT variant is on; strictly worse than Beast. |
| Professor's receiver stream | Unknown host/port/protocol, TCP or UDP | Adapters behind one interface so UDP is a new adapter, not a refactor; choice lives in `receiver.toml`. |
| pyModeS v3 | `decode()`, stateful `PipeDecoder` (CPR pairing, TTL eviction); Beast via its `modes live` CLI; Python 3.11+; not backward compatible with 2.x | Use for DF/TC decode and reference positions; the CPR *consistency* logic (odd/even pairing gaps, global vs local decode agreement, decode vs receiver range) is our own plugin. Verify API when planning phase 5. |
| Cesium Ion | `VITE_API_KEY` env + Ion asset 3387697 (plane model) | Same as legacy; keep token out of git. |

### Internal Boundaries

| Boundary | Communication | Notes |
|----------|---------------|-------|
| adapter -> decode -> tracker | async iterator -> `Observation` (single type) | Only normalization point; downstream is source-agnostic except capability checks. Adapters count/drop malformed frames, never raise. |
| tracker -> plugin host | `Observation` + read-only `TrackView` | Plugins must not mutate shared track state. |
| plugin <-> framework | `plugin_api` only (`Verdict`, `Reason`, `RunContext`) | Stable, versioned public API; plugin `version` recorded in every run. |
| host -> alert policy -> publisher | in-process events; 1 Hz snapshot | WS hub only serializes and broadcasts. |
| injector <-> pipeline | **files only**, no imports | Dependency rule above. |
| evaluator <-> plugins | **run dir files only** | The evaluator reads verdict/alert files and labels; never calls plugin code. |
| browser <-> server | WebSocket JSON, versioned (`data.v`) | Additive evolution; clients ignore unknown topics/fields. |

## Open Questions / Flags for the Roadmap

1. **Raw capture availability (highest risk).** Beast recordings are needed for CPR and a realistic duplicate-ICAO/RSSI baseline. Ask the professor/Group 9 for a 10-30 minute Beast capture early; fallback is a synthesized baseline (plumbing only).
2. **Professor's wire protocol.** Beast preferred, SBS acceptable via capabilities. If SBS-only, `cpr`, `rssi_dist` and `integrity` cannot be claimed on live data; they remain evaluable on recorded Beast/aircraft.json data.
3. **Confirm moving `legacy/cesium_app` to `web/`** vs editing in place. Recommended: commit baseline, then `git mv`.
4. **Plugin audience:** is anyone besides the group going to write plugins? If yes, invest in the authoring guide/testkit in A3; if no, keep the API but trim docs. Out-of-process (non-Python) plugins deferred pending an actual need.
5. **Track association for duplicate ICAO** (splitting one ICAO into two concurrent tracks, deciding which is legitimate) is the one genuinely algorithmic component in the tracker; flag for deeper phase research.
6. **Raw-frame injector** (DF17 encode, CRC-24, CPR encode, odd/even pairing, realistic signal bytes) is a self-contained sub-project; flag phase 5 for deeper research. Decoded-level injection covers all four attack types without it.
7. **Timestamp quality for dt.** Prefer source-provided inter-message timing (SBS gen date/time; Beast counter deltas) over TCP arrival time to avoid false jumps from socket batching; anchor absolute time with arrival time. Measure on a real feed.
8. **Metric definitions need team sign-off** (attribution window `grace_s`, how duplicate-ICAO credit is assigned, FPR denominator) before numbers are quoted in a report.
9. **pyModeS v3 throughput** is unmeasured; benchmark before deciding on multiprocessing.

## Sources

- `/Users/matthew/group-11-adsb-spoofing/.planning/PROJECT.md` (requirements, constraints, scope) - HIGH
- `/Users/matthew/group-11-adsb-spoofing/legacy/cesium_app/src/{app.js,services/ws.js,dummy-dump1090-server.js,test.txt}` (read directly; record, ICAO and field counts computed from the file) - HIGH
- pyModeS v3 README, https://github.com/junzis/pyModeS (decode(), PipeDecoder, Beast via `modes live`, Python 3.11+, v2 incompatibility) - MEDIUM (single README; no release number, CPR API not documented there)
- readsb aircraft.json field reference, https://github.com/wiedehopf/readsb/blob/dev/README-json.md (hex, seen, seen_pos, nic, rc, nac_p, nac_v, sil, rssi, `~` non-ICAO prefix) - MEDIUM-HIGH
- dump1090/readsb default ports (30002 raw, 30003 SBS, 30004/30005 Beast) via FlightAware forum threads and readsb/dump1090-mutability man pages surfaced by web search - MEDIUM (community sources, not official FlightAware docs)
- SBS BaseStation 22-field layout and Beast frame structure from established knowledge (woodair.net fetch failed with a connection reset) - MEDIUM; verify against dump1090 source in phase research
- Evaluation design (dev/test split, Wilson intervals, threshold-free AUC, baseline sanity detectors) is standard benchmarking practice, not sourced from a specific document - MEDIUM

---
*Architecture research for: ADS-B spoofing-detection testing framework with trust visualization*
*Researched: 2026-12-10*
