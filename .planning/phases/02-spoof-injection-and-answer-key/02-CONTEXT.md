# Phase 2: Spoof Injection and Answer Key - Context

**Gathered:** 2026-12-10
**Status:** Ready for planning (decisions below were made by Claude at its discretion; Matthew can override any of them in PR review)
**Builds on:** Phase 1 in PR #2 (branch `claude/project-thread-qbc9p8`, plans and code: `.planning/phases/01-contracts-and-ingest/`, `backend/src/adsb_trust/`), decisions D-00..D-24, and `.planning/CONVENTIONS.md` (cite everything). Phase 2 decisions are numbered from D-30 so the two sets never collide.

<domain>
## Phase Boundary

Stage 2 of the suite: take a recording in the Phase 1 canonical format, add spoofs to it, and write down every message we added or changed (the answer key). Then group many such scenarios into named suites with a dev/test split, clean scenarios and hard negatives.

In scope (SCEN-01..09):
1. A seeded **synthetic benign-traffic generator** (`adsbt synth`), because the only real data we have (Group 10's `test.txt`) is about 9 seconds long and attacks need minutes (see D-31).
2. A **field profile** (`adsbt profile`) measured from a real recording, so injected messages copy real field statistics (SCEN-08).
3. The **injector** (`adsbt inject`): recording + attack spec + seed → scenario, byte-identical on rerun (SCEN-01), with five attack types (SCEN-02..06), attacker tiers T0-T3 and an attacker RF model (SCEN-08).
4. The **answer key**: per-message labels and per-attack intervals, in a sidecar folder detectors never see (SCEN-07).
5. **Suites** (`adsbt suite build`): named sets of scenarios with dev/test split, clean scenarios and hard negatives (SCEN-09).
6. A **leakage probe** that fails CI if injected messages can be told apart from real ones by things that are not the attack itself (success criterion 4).

Out of scope: running detectors and scoring (Phase 3), the detectors themselves (Phase 4), feeding scenarios over TCP (Phase 5), raw Beast frame injection with CPR encoding and CRC (RAW-01, v2). Injection here is at the decoded-observation level ("post-receiver", D-35).

**In plain words:** we build a machine that makes fake-but-realistic aircraft data, then plants fake aircraft and fake changes into it, and keeps a perfect secret list of what it faked. Later phases use that list to grade the detectors. We also build an alarm that goes off if our fakes are "too easy" to spot for the wrong reasons (for example, if every fake plane has a suspiciously round number), because then the grades would be meaningless.

</domain>

<decisions>
## Implementation Decisions

### Citation rule (Matthew, 2026-12-10)
- **D-30:** Everything is cited. Every attack type, tier, physical constant, receiver behavior, format fact and library used in this phase has a source in `02-RESEARCH.md` § Sources, keyed `[S1]`, `[S2]`, ... Code carries the same keys:
  - Every attack module declares `CITATIONS: tuple[str, ...]` (source keys) and a one-line `ORIGIN` sentence; a test fails if an attack type is registered without them.
  - Every attack spec TOML has a `[cite]` table (`sources = ["S3", "S5"]`, `note = "..."`), copied into `truth.json` so every row of the Phase 3 report can name where its attack comes from.
  - Anything derived from Group 10's Hesperus project (the `test.txt` data, field statistics measured from it) carries the credit line in D-30a in its manifest, profile and docs.
  - Every new module in `sim/`, `injector/`, `labels/` and `scenarios/` has a `Sources:` section in its docstring (`.planning/CONVENTIONS.md` rule 2); Phase 1's `tests/test_citations.py` is extended to cover these folders.
  - `CREDITS.md` (from Phase 1) gets the new sources, the new dependency (scikit-learn) and a row for each new use of Group 10 data.
- **D-30a:** Credit line for reused Group 10 material: "Sample ADS-B data (`test.txt`) and the Cesium globe come from Hesperus, UIUC Group 10 (Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan), MIT License, copyright 2025 Derek Warner; see `group_10_project-main/README.md` and `LICENSE`." It goes into `ScenarioManifest.source.credit` (D-46), every derived `profile.json`, `docs/attacks.md`, and the Group 10 table in `CREDITS.md`. (Phase 1's `RecordingManifest.source` has no credit field; its fixture README carries the credit, and we do not change that contract.)

### Baseline traffic
- **D-31:** `test.txt` is real but only ~9.1 s long (Phase 1 research §1), with 93 aircraft that have positions. That is enough for plumbing and the leakage probe, not for replay, drift or time-to-detect. So Phase 2 adds `adsbt synth`: a seeded simulator of benign traffic around a configured receiver, producing a normal Phase 1 recording (`synthetic: true`, `time.kind: synthetic`). Defaults: receiver at the `test.txt` position centroid (41.62 N, -87.99 W, Chicago area, `provenance: estimated`), 20 min, ~80 aircraft in view, coverage radius 250 NM. Field values are drawn from the `test.txt` profile (D-33).
- **D-32:** Synthetic observations use `src: "sim"`, which Phase 1 added at our request (commit f23651a in PR #2). Plan 02-01 makes the matching additive change Phase 1 left to us: `SourceInfo.format` gains `"sim"` (manifest schema stays 1.0, JSON Schema regenerated). Injected messages never get their own tag: they copy the host recording's `src` (a separate tag would leak the label, research PITFALLS Pitfall 2). Synthetic recordings are per-message like Beast: kinds `position`, `velocity`, `ident`, `status`, with capabilities `position, velocity, identity, rssi, rssi_per_message, integrity, per_message, timestamps`.
- **D-33:** `adsbt profile <recording>` measures a **field profile** (`profile.json`, deterministic): joint distribution of `(version, nic, nac_p, nac_v, sil, category)`; field-presence patterns per `(src, kind)`; callsign shapes (airline-prefix + digits, N-number) and the real prefixes seen; ICAO 24-bit address prefixes; altitude, ground speed and vertical-rate distributions per category; RSSI distribution, and an RSSI-vs-range fit when the receiver location is known; message rates per kind. Injected and synthetic messages sample from this profile. The profile carries the source recording's sha256 and credit line.

### Trajectories and messages
- **D-34:** One kinematic model for everything that flies (benign synth, ghosts, duplicate-ICAO clones): piecewise legs (straight great-circle, constant-rate turn, climb/descent at constant vertical rate, holding pattern), evaluated at any event time. Turn rates default to standard rate, 3 deg/s [S12]; airliner climb/descent up to 4,000 ft/min. Geodesy is spherical-earth numpy (haversine, destination point) in `adsb_trust/geo.py`, shared with Phase 4 (research STACK §"pyproj: skip initially").
- **D-35:** An **emitter** turns a trajectory into observations: ADS-B rates of about 2 Hz position and velocity, 0.2 Hz identification, ~0.4 Hz status [S6][S7], with per-message jitter; reception loss rising with range (no fixed cadence, Pitfall 2); values quantized like the real system: lat/lon through a real CPR encode then pyModeS decode (~5 m grid [S7]), altitude 25 ft, ground speed 1 kt, vertical rate 64 ft/min [S7]. Field presence follows the profile's patterns. For `ajson` hosts the emitter writes `snapshot` + `position` lines the way Phase 1 converts `test.txt` (D-09), so injected aircraft look like converted ones. All injection is **post-receiver** (decoded values, no raw frames, no CRC); the scenario manifest says so (`layer: "post_receiver"`, Pitfall 7).
- **D-36:** dump1090's position speed check [S11] is modeled, not enforced: each attack's truth record gets `passes_speed_gate: bool` computed with dump1090-fa's rule (allowed distance = 500 m + (elapsed + 1 s) x max(4/3 x speed, 200 kt)). This tells the report which attacks a real receiver would have filtered out before any detector saw them.

### Attacker model
- **D-37:** Five attack types, each in `injector/attacks/<type>.py`, each cited (D-30):

  | Type (`type`) | What it does | Magnitude (swept) | Sources |
  |---|---|---|---|
  | `ghost` | Adds an aircraft that does not exist (new ICAO, plausible path) | `count` of ghosts | [S1][S2][S3][S4] |
  | `path_shift` | From onset, moves a real aircraft's reported positions by a fixed offset (trajectory modification) | `offset_km` 0.5 / 2 / 10 | [S1][S2][S4] |
  | `replay` | Re-sends a recorded track segment later (`same_icao` after the original left, or `new_icao`) | `delay_s` | [S2][S9] |
  | `dup_icao` | Adds a second aircraft using a real aircraft's ICAO while the real one is still flying (masquerade) | `separation_km` | [S2][S9] |
  | `drift` | From onset, slowly walks one field (position, altitude, speed or heading) so each step looks plausible | `rate` (m/s, ft/msg, kt/msg or deg/msg); Ngamboe et al. values +82 ft, +1.9 kt, +1 deg per message as the "paper" preset | [S5][S4] |

- **D-38:** Every attack has an **attacker tier** (Pitfall 1), stored in its truth record and swept by suites:
  - **T0 naive:** fields random or constant (e.g. NIC/NACp random, RSSI fixed), no velocity consistency.
  - **T1 kinematic:** smooth path; reported velocity matches the position track.
  - **T2 field-consistent:** T1 + version/NIC/NACp/SIL/category/callsign drawn jointly from the profile.
  - **T3 physically aware:** T2 + RSSI computed from the claimed position with the benign RSSI-vs-range fit (the attacker knows the receiver). Only allowed when the host recording's receiver location is known; otherwise the spec is rejected.
  Expected result (a finding, not a bug): RSSI and integrity checks lose power at T2/T3.
- **D-39:** **Attacker RF model** (`rf_model` in the spec): `fixed` (constant dBFS, T0), `attacker_site` (default for T0-T2: one ground transmitter at a configured site and power; RSSI from log-distance path loss to the *transmitter*, not to the claimed position, plus Gaussian noise [S8][S10]), `distance_consistent` (T3: RSSI from the claimed position). Benign synthetic RSSI uses the same path-loss model from the true aircraft position. RSSI only appears where the host recording has the `rssi` capability (none for SBS).
- **D-40:** Attacks that a host recording cannot express are rejected with a clear error, not silently degraded: `dup_icao` needs `per_message` (aircraft.json merges by ICAO, so a duplicate cannot appear in `test.txt`); `replay` needs a source segment of at least `min_segment_s` (default 60 s) and a recording long enough to place it later; T3 needs a known receiver. The suite builder skips and reports such combinations.
- **D-41:** Ghost and clone ICAO addresses are drawn from prefixes seen in the profile (US block `a…` for `test.txt` [S17][S18]), avoiding every ICAO already in the recording. Ghost onset (T1+): appears at the coverage edge or climbing out below 3,000 ft near the receiver, never fully formed mid-coverage; T0 may spawn anywhere (a known tell, recorded as such).

### Answer key (SCEN-07)
- **D-42:** A scenario folder:
  ```
  <scenario>/
    obs.jsonl[.gz]      # Phase 1 canonical recording (what detectors get)
    manifest.json       # Phase 1 RecordingManifest of obs.jsonl
    scenario.json       # ScenarioManifest: inputs, hashes, seed, versions, layer, split, tags
    truth/
      labels.jsonl      # one line per injected or modified message
      truth.json        # attack intervals and benign events
  ```
  The `truth/` folder is the only place labels exist. Phase 3's host is given `obs.jsonl` only; import rules forbid `plugin_api` and `detectors` from importing `adsb_trust.labels`, `injector`, `sim` or `scenarios` (extends Phase 1 D-03).
- **D-43:** `labels.jsonl` rows (sorted by `id`): `id` (new obs id), `attack_id`, `action` (`injected` | `modified`), `changed` (field names, for `modified`), `orig` (original values of changed fields), `src_id` (original id for `modified`, null for `injected`), `stream` (`spoof` for duplicate-ICAO clones, so the two same-ICAO streams can be told apart), and per-message magnitude where it varies (`offset_m` for drift). Ids not listed are legit. Removed messages are never part of an attack; benign `dropout` removals are listed in `truth.json`.
- **D-44:** `truth.json`: `attacks[]` with `attack_id`, `type`, `tier`, `icao`, `target_icao` (for attacks on real aircraft), `t_onset`, `t_end`, `magnitude` (`name`, `value`, `unit`), `rf_model`, `params` (full resolved spec), `cite` (D-30), `n_messages`, `passes_speed_gate`; `benign_events[]` (hard negatives: `type`, `icao`, `t_start`, `t_end`, `params`); `exposure` (legit aircraft-seconds per ICAO, for the Phase 3 false-alarm-per-aircraft-hour denominator, with gaps over 60 s not counted).
- **D-45:** Ids are reassigned after merging: every output observation sorted by `(t, tiebreak)` where `tiebreak` is a seeded hash of the message's origin, so injected messages are not always first or last at equal times (Pitfall 2 "ordering"). Original legit order is preserved among legit messages.

### Reproducibility (SCEN-01)
- **D-46:** `ScenarioManifest` (pydantic, `schema_version "1.0"`, extra forbidden): `name`, `source` (recording name, sha256 of its `obs` file and manifest, `credit`), `specs` (canonical resolved attack specs and their sha256), `seed`, `injector_version`, `versions` (adsb_trust, numpy, pyModeS: numpy's generator streams are part of the output), `layer`, `split`, `tags`, `outputs` (sha256 of obs, labels, truth), `counts` (per attack and label). No wall-clock values. Scenario `manifest.json` copies the source's `synthetic` flag (it describes the base traffic; refines Phase 1 D-11 so clean and attacked scenarios carry identical flags).
- **D-47:** Randomness: one `numpy.random.SeedSequence(seed)`; each attack gets a child stream keyed by its position-independent `attack_id` hash, so adding an attack to a spec does not change the others [S13]. No `random` module, no global numpy RNG, no `hash()` (salted per process), no set iteration in output paths. Tests: same inputs twice → byte-identical folder (all five files); different seed → different obs.
- **D-48:** Spec files are TOML (stdlib `tomllib`, matching Phase 1's `configs/receiver.toml`), validated by pydantic discriminated unions on `type`. Committed under `configs/attacks/` and `configs/suites/`.

### Suites (SCEN-09)
- **D-49:** A suite TOML lists scenario groups: base recording (or synth config + seed), attack spec(s), tiers, magnitude levels, seeds, `split`, `tags`. `adsbt suite build` materializes `data/suites/<suite>/<scenario>/` plus `suite.json` (index with every scenario's hash, split and tags). Splits are by **base recording and seed**, never by message; the builder fails if a base recording seed or attack seed appears in both dev and test, and test uses different RF-model parameters (Pitfall 15).
- **D-50:** Each suite has three kinds of scenario: **attack** (one or more attacks), **clean** (zero attacks, same bases; for false alarms), **hard negative** (zero attacks, benign events that tempt detectors). Benign event generators: `turn` (standard and 5 deg/s), `steep_climb`/`steep_descent` (to 4,000 ft/min), `go_around`, `holding`, `dropout` (10-90 s gap then reappear moved), `edge_of_coverage` (sparse, weak messages), `integrity_dip` (NIC/NACp drop as during GNSS interference [S14]), `close_pair` (two aircraft under 1 NM apart, parallel approach). Each lands in `truth.json` `benign_events`.
- **D-51:** Two committed suite configs: `ci-mini` (small, built in CI in under a minute: test.txt-based ghost/path_shift/drift scenarios plus a 5 min synth base with every type, one clean, two hard negatives) and `core-v1` (full matrix: 5 types x tiers x 3 magnitudes x 3 seeds per split, about 30 min of synth traffic per base, plus clean and hard negatives; built locally, gitignored, with `suite.json` committed so results are traceable).

### Leakage probe (SCEN-08, criterion 4)
- **D-52:** `adsbt leakage-probe <suite>` trains a small classifier (scikit-learn `HistGradientBoostingClassifier`, `GroupKFold` by ICAO, fixed `random_state`) [S15] to tell injected from legit messages, on two feature sets:
  - **Artifact features** (things no published method uses as evidence): field-presence bitmap, decimal precision of lat/lon/alt/gs/track, callsign shape, ICAO prefix, inter-message gap and its variability per aircraft, kind mix, rank among equal-time messages.
  - **Field features** (`version`, `nic`, `nac_p`, `nac_v`, `sil`, `category`, RSSI marginal).
  Gate: cross-validated AUROC on artifact features <= 0.60 for every attack type and tier; on field features <= 0.60 for T2 and T3. A **positive control** (a deliberately leaky injector variant with `SPOOF`-style callsigns and integer-rounded positions) must score >= 0.90, proving the probe can see leaks. The test runs on `ci-mini` in the normal (not `slow`) CI test step and fails the build on any gate breach [S16].
- **D-53:** Known limit, written into the probe report: on a synthetic base, injected and benign traffic come from the same emitter, so the probe is only strong on real bases (`test.txt` today, the professor's Beast capture later). The probe is rerun when a real capture arrives.

### Claude's Discretion
- Exact internal module split under `sim/`, `injector/`, `labels/`, `scenarios/`.
- Default numbers not fixed above (jitter spreads, loss-vs-range curve shape, attacker power), as long as each is documented with its source or marked "our assumption".
- CLI flag spelling and console output.

</decisions>

<metric_inputs_for_phase_3>
## Proposed Metric Inputs (Phase 3 decides; Phase 2 only records the data)

Research flagged four metric questions for this phase. Phase 2 writes the data each needs; the definitions below are proposals for Phase 3 sign-off:
1. **Grace window:** an alert counts for an attack if active in `[t_onset, t_end + 30 s]`. Data: `t_onset`, `t_end`.
2. **Duplicate-ICAO credit:** credited if an alert on that ICAO is active while the spoof stream is transmitting, or a verdict's `obs_id` is a `stream: spoof` message. Data: `stream` in labels.
3. **False-alarm denominator:** legit aircraft-hours from `truth.json` `exposure`, on clean and hard-negative scenarios.
4. **Attacks a receiver would have filtered:** reported separately using `passes_speed_gate`.

</metric_inputs_for_phase_3>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

- `.planning/ROADMAP.md` § Phase 2 (goal, five success criteria) and § Execution Notes (research flags)
- `.planning/REQUIREMENTS.md` § Stage 2: SCEN-01..09
- `.planning/phases/01-contracts-and-ingest/01-CONTEXT.md` (PR #2): Observation (D-04..D-08), time base (D-09, D-10), manifest (D-11..D-13), capabilities (D-12), import rules (D-03)
- `.planning/phases/01-contracts-and-ingest/01-RESEARCH.md` §1 (measured test.txt facts)
- `.planning/research/PITFALLS.md` Pitfalls 1, 2, 7, 12, 14, 15, 18, 20
- `.planning/research/ARCHITECTURE.md` § Pillar 2 (scenario/dataset layer), § Internal Boundaries
- `.planning/research/FEATURES.md` § attack table and literature pattern
- `.planning/phases/02-spoof-injection-and-answer-key/02-RESEARCH.md` (this phase; § Sources is the citation list)
- `group_10_project-main/cesium_app/src/test.txt` (Group 10 Hesperus data, credit D-30a)

</canonical_refs>

<code_context>
## Existing Code Insights

- Phase 1 (being implemented in parallel) provides: `adsb_trust.schema` (`Observation`, `Capability`, `RecordingManifest`), `adsb_trust.recording` (`write_recording`, `read_observations`, deterministic JSONL/gzip), `adsb_trust.ingest` (ajson converter for `test.txt`), the Typer CLI `adsbt`, CI with pytest/mypy/ruff/lint-imports. Phase 2 imports these and adds no new I/O format for observations.
- Phase 1's deterministic writer (sorted keys, gzip `mtime=0`) is reused for labels and truth files.
- New packages: `adsb_trust/geo.py`, `adsb_trust/sim/`, `adsb_trust/labels/`, `adsb_trust/injector/`, `adsb_trust/scenarios/`.

</code_context>

<specifics>
## Specific Ideas

- Matthew is new to spoofing detection: `docs/attacks.md` explains each attack and tier in two or three plain sentences with a tiny picture-in-words ("the plane is really here, but the messages say it is 2 km to the left"), and names the paper it comes from.
- Credit Group 10 visibly (D-30a), not only in a license file.

</specifics>

<deferred>
## Deferred Ideas

- Raw Beast frame injection (DF17 encode, CRC-24, CPR encode both parities, signal byte): RAW-01, v2. Phase 2's CPR quantizer is written so that work can reuse it.
- Aircraft disappearance / message deletion attacks and ghost flooding at scale [S2]: not in SCEN-01..09; easy to add later as `attacks/<type>.py`.
- A blind-authored scenario written by a teammate who has not seen detector thresholds (Pitfall 1): ask Matthew to recruit someone during Phase 4.
- Cross-checking our labeling scheme against the Mendeley injection dataset [S4]: optional, Phase 3 or 4.

</deferred>

<questions_for_matthew>
## Open Questions (non-blocking; defaults above apply until answered)

1. Is a simulated baseline acceptable for most of the suite until the professor's capture arrives? (Default: yes, clearly flagged `synthetic: true` everywhere, and every report says so.)
2. Should the receiver default stay at the `test.txt` centroid (Chicago area), or use the professor's receiver location once known? (Default: centroid now, switch via `configs/receiver.toml`.)

</questions_for_matthew>

---

*Phase: 02-spoof-injection-and-answer-key*
*Context gathered: 2026-12-10*
