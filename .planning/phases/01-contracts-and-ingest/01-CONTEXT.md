# Phase 1: Contracts and Ingest - Context

**Gathered:** 2026-12-10
**Status:** Ready for planning (decisions below were made by Claude at its discretion; Matthew can override any of them in PR review)

<domain>
## Phase Boundary

Stage 1 of the suite (ingest) plus the two frozen contracts everything else builds on:

1. A converter that turns every kind of ADS-B data we may get (`test.txt` aircraft.json snapshots from the Hesperus project, dump1090 Beast binary captures, dump1090 SBS/BaseStation text captures) into one canonical per-message JSONL format with event timestamps, plus a manifest per recording.
2. The detector plugin contract (a versioned Python `Protocol`) and the verdict contract (what a detector answers), with a published JSON Schema and a mock verdict stream so the live track (Phase 5) can start without real detectors.

Out of this phase: spoof injection and labels (Phase 2), the plugin host, loader, crash isolation and scoring (Phase 3), real detectors (Phase 4), TCP sockets, the fake feed server and the WebSocket server (Phase 5). The first step renames `legacy/` to `group_10_project-main/` (Matthew's request). Moving the Cesium app out of it into `web/` is not in this phase (needs Matthew's confirmation; see Deferred).

**In plain words:** we make a "universal adapter" so any ADS-B data looks the same to the rest of the system, and we write down the exact rules for what a detection algorithm gets as input and what it must answer.

</domain>

<decisions>
## Implementation Decisions

### Step 1: rename the legacy folder (Matthew, 2026-12-10)
- **D-00:** The first task of the phase renames `legacy/` to `group_10_project-main/` (the original folder name on Matthew's Mac) with `git mv`, and updates every reference to `legacy/` in `.planning/`, `.claude/CLAUDE.md`, and any config. All later tasks and these docs use the new path (`group_10_project-main/cesium_app/src/test.txt`). Historical research files keep their wording but get a one-line note at the top that `legacy/` is now `group_10_project-main/`.

### Project skeleton
- **D-01:** One Python package `adsb_trust` under `backend/` (src layout, hatchling, `uv` with a committed `uv.lock`), Python >=3.12, CLI entry point `adsbt` (Typer). Matches `research/ARCHITECTURE.md` "Recommended Project Structure".
- **D-02:** Tooling from `research/STACK.md`: pytest 9.2 + hypothesis, ruff, mypy (strict on `schema/` and `plugin_api/`), import-linter 2.17 for layer rules. A GitHub Actions workflow runs all four on every push and PR.
- **D-03:** Import rules enforced from day one (Pitfall 3): `plugin_api` may import only `schema`; nothing under `detectors/` may import `ingest`, `recording`, or (later) `labels`/`injector`/`evaluator`. Phase 1 creates the contracts with the packages that exist; later phases add packages to them.

### Canonical recording format (DATA-01)
- **D-04:** One observation per line in `obs.jsonl` (optionally `obs.jsonl.gz`, written with gzip `mtime=0` so output stays byte-identical). Every line has `v` (schema major version, `1`), `id` (0-based, monotonic in file), `t` (event time in seconds, float), `src` (`ajson` | `sbs` | `beast`), `icao` (6 lowercase hex chars; a leading `~` is allowed for non-ICAO TIS-B addresses, as in dump1090). All other fields are optional and **omitted when unknown, never zero-filled**.
- **D-05:** Optional fields use explicit units in their names: `lat`, `lon` (deg WGS84), `alt_baro_ft`, `alt_geom_ft`, `on_ground` (bool; aircraft.json's `alt_baro: "ground"` becomes `on_ground: true` with no altitude), `gs_kt`, `track_deg`, `vrate_fpm`, `callsign` (trimmed), `squawk` (string), `rssi_dbfs`, `nic`, `nac_p`, `nac_v`, `sil`, `version`, `category`, plus raw-frame fields for Beast: `raw` (hex), `df`, `tc`, `crc_ok`, `cpr_fmt`, `cpr_lat`, `cpr_lon`. Also `t_recv` (host receive time) when the source has one.
- **D-06:** `kind` tells which message produced the line: `position`, `velocity`, `ident`, `status` (op status / integrity), `snapshot` (an aircraft.json record minus its position), `other` (DF4/5/11/20/21 and anything we do not decode; kept because duplicate-ICAO evidence needs every message).
- **D-07:** Beast lines keep both the raw frame and decoded fields. Decoding uses pyModeS 3.7.0 stateless `decode()` only (never `PipeDecoder`, never the batch form with timestamps, which pairs CPR frames internally). Positions are decoded by our own even/odd pairing with `pyModeS.position.airborne_position_pair` inside a 10 s window, with **no reasonableness filter**, so anomalies reach detectors. The decoder version goes in the manifest; `adsbt convert` can re-decode from `raw`.
- **D-08:** Detectors never read `obs.jsonl` files directly; they receive `Observation` objects (frozen, slotted dataclass) from the host. The same dataclass is the JSONL row.

### Time base (DATA-01, DATA-03)
- **D-09:** `t` is the best estimate of when the data was true ("event time"), never wall-clock at conversion. Per source:
  - **ajson (`test.txt`):** no `now` field exists, so time is inferred. Records are split into snapshots (a new snapshot starts when an ICAO repeats). The gap between snapshots is inferred from `seen` deltas of aircraft that got no new messages (measured: 2.1 s, then 1.0 s six times). Snapshot 0 is at `t=0.0`. A position line gets `t = snapshot_t - seen_pos`; a snapshot line gets `t = snapshot_t - seen`. A position whose computed time equals the previous position's time for that aircraft (within 0.15 s) is a stale repeat and is **not** emitted again.
  - **SBS:** dump1090 writes local time without a zone. The converter requires a time zone (`--tz`, default from `configs/receiver.toml`, falling back to `America/Chicago`) and records it in the manifest.
  - **Beast capture file (`.beast`, raw socket bytes):** `t` comes from the 48-bit MLAT counter, relative to the first frame, at a configurable clock (`--beast-clock 12e6` default, `1e9` for Radarcape), with wraparound handling. No absolute origin unless given (`--t0`).
- **D-10:** The manifest `time` block records `kind` (`absolute` | `relative` | `inferred` | `synthetic`), `synthetic_time` (bool, **true** for `inferred` and `synthetic`), `method` (free text, e.g. `inferred_from_seen_deltas`), the clock rate or time zone used, and `origin` (epoch seconds or null). `test.txt` converts with `kind: inferred`, `synthetic_time: true` (DATA-03).

### Manifest (DATA-02)
- **D-11:** `manifest.json` next to `obs.jsonl`, a pydantic model `RecordingManifest` with `schema_version: "1.0"`. Fields: `name`, `source` (`format`, original file name, `sha256` of the source bytes, `size_bytes`), `output` (`file`, `sha256` of `obs.jsonl`), `converter` (`name`, package version, pyModeS version, options used), `receiver` (`lat`, `lon`, `alt_m`, `provenance`: `configured` | `estimated` | `unknown`; all null when unknown), `synthetic` (bool: is the *traffic* made up; false for `test.txt`, true for anything an injector or simulator produced), `time` (D-10), `capabilities` (D-12), `counts` (`observations`, `aircraft`, `positions`, `by_kind`, `by_src`), `t_min`, `t_max`.
- **D-12:** Capabilities are a closed enum shared by recordings and plugins: `position`, `velocity`, `identity`, `rssi`, `rssi_per_message` (Beast only; aircraft.json RSSI is an 8-message average), `integrity` (NIC/NACp/SIL), `raw_frames`, `per_message` (every message visible, so duplicate ICAOs can show; false for aircraft.json), `timestamps` (true only for `absolute` or `relative` time).
- **D-13:** No wall-clock value in the manifest or the obs file, so converting the same input twice gives byte-identical output. This sets the pattern Phase 2 needs for SCEN-01.
- **D-14:** Receiver location lives in `configs/receiver.toml` (lat, lon, alt_m, source host/port/protocol placeholders). It is optional; when absent the manifest says `unknown` and later RSSI detectors report "not applicable" (Pitfall 10). No hard-coded receiver constant anywhere.

### Plugin contract (PLUG-01)
- **D-15:** `plugin_api` is the only module plugin authors import (plus `schema`). `API_VERSION = "1.0.0"` (semver); breaking changes need a major bump.
- **D-16:** `Detector` is a `typing.Protocol` matching the roadmap wording: class attribute `meta: ClassVar[DetectorMeta]`; `reset(ctx: RunContext) -> None` (called before every scenario and on replay loop or seek); `update(obs: Observation, track: TrackView) -> Verdict | None` (called once per observation the detector can use; `None` means "no change in opinion"). No `on_tick` in v1 (decay belongs to the shared alert policy in Phase 3).
- **D-17:** `DetectorMeta`: `name`, `version`, `api_version`, `requires: frozenset[Capability]`, `reason_codes: Mapping[str, str]` (code → one-line description), `params: Mapping[str, ParamValue]` (defaults), `default_threshold: float`, `citation: str | None` (filled in Phase 4).
- **D-18:** `RunContext` gives the receiver location (or None), the source capabilities, a seeded `numpy.random.Generator`, and resolved params. It deliberately has **no clock and no label access** (PLUG-03 enforcement comes in Phase 3, but the shape is fixed now).
- **D-19:** `TrackView` is a read-only Protocol: `track_id`, `icao`, latest known value and its event time per field, and a short history of positions. Phase 1 ships a trivial `IcaoTrackView` (track_id = icao) for tests; the Phase 3/5 tracker that splits duplicate ICAOs into separate tracks implements the same Protocol, so the contract does not change.

### Verdict contract (PLUG-02)
- **D-20:** **`score` is trust: 1.0 = fully trusted, 0.0 = certainly spoofed** (matches "trust colors" on the globe; the evaluator in Phase 3 uses `1 - score` for ROC). `score` is required when `status == "ok"` and must be null otherwise.
- **D-21:** `status`: `ok` | `warming` (not enough data yet) | `na` (input lacks a required capability) | `error` (detector failed). `warming`, `na` and `error` are never counted as a pass anywhere.
- **D-22:** `Verdict` fields: `detector`, `icao`, `track_id`, `t` (event time of the observation that caused it), `obs_id`, `score`, `status`, `reasons: tuple[Reason, ...]`. `Reason`: `code` (UPPER_SNAKE, must be declared in `meta.reason_codes`), `severity` (0..1), `message` (one human-readable sentence, e.g. "Position jumped 38 km in 1 s"), `evidence` (flat map of JSON scalars, numbers with units in the key name).
- **D-23:** JSON Schemas are generated from the dataclasses with pydantic `TypeAdapter` (verified to work on stdlib dataclasses) and committed under `docs/schema/` (`observation.v1.json`, `verdict.v1.json`, `manifest.v1.json`). A test fails if the committed schema differs from the generated one.
- **D-24:** A deterministic `MockDetector` and `adsbt mock-verdicts` command produce a verdict stream for any recording (cycling all statuses, several reason codes, scores across the range). Its output for the `test.txt` fixture is committed as `fixtures/verdicts/hesperus_testtxt.mock.verdicts.jsonl` and validates against `verdict.v1.json`. `docs/protocol/ws-v1.md` documents the WebSocket envelope that will carry verdicts (keeps legacy `{"topic":"aircraft","data":{"aircraft":[...]}}`, adds a `verdicts` map per aircraft keyed by detector, adds `track_id`).

### Added during implementation (2026-12-10)
- **D-25:** Cite everything (Matthew). `CREDITS.md` credits Group 10's Hesperus (code, test.txt, globe, WS protocol) by name and license, plus specs, libraries and papers; modules in `ingest/` and `wire/` carry a `Sources:` docstring section (checked by `tests/test_citations.py`). Convention text: `.planning/CONVENTIONS.md`.
- **D-26:** `src` gains `sim` (made by our own traffic simulator), requested by the Phase 2 planning thread. Injected spoof messages keep the host recording's `src`, so `src` never leaks a label. Additive; API stays 1.0.0 because Phase 1 is not released yet.

### Claude's Discretion
- Internal module names below `adsb_trust/` beyond `schema`, `plugin_api`, `ingest`, `recording`.
- Exact CLI flag spelling, console output formatting, error message wording.
- Fixture construction details (as long as Beast fixtures include `0x1A` escapes and split-read cases).

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project scope and requirements
- `.planning/ROADMAP.md` § Phase 1 — goal and the four success criteria
- `.planning/REQUIREMENTS.md` § Stage 1 and § Stage 3 — DATA-01..03, PLUG-01, PLUG-02
- `.planning/PROJECT.md` — constraints (Python, no RF, reuse globe, Group 9 boundary)

### Research
- `.planning/research/STACK.md` §1-3, §6-7 — pyModeS 3 API, Beast framing and escaping, SBS limits, recording formats, plugin API sketch
- `.planning/research/ARCHITECTURE.md` § Source capability model, § Pillar 1, § Pillar 2 Formats — capability table, plugin sketch, obs line format
- `.planning/research/PITFALLS.md` § What the legacy data actually is, Pitfalls 3, 4, 5, 8, 9, 10, 17 — measured test.txt facts, contract churn, clocks, RSSI units, parser traps
- `.planning/phases/01-contracts-and-ingest/01-RESEARCH.md` — this phase's research (new measurements of test.txt timing, pyModeS checks)

### Legacy inputs (paths after the D-00 rename; before it they are under `legacy/`)
- `group_10_project-main/cesium_app/src/test.txt` — sample data (1627 lines, each a JSON-encoded string containing an aircraft.json record)
- `group_10_project-main/cesium_app/src/dummy-dump1090-server.js` — current WS envelope the globe expects
- `group_10_project-main/cesium_app/src/app.js`, `group_10_project-main/cesium_app/src/types.ts` — fields the globe reads

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- None in Python: the repo has no backend code yet (legacy Julia backend is broken and out of scope).
- `group_10_project-main/cesium_app/src/dummy-dump1090-server.js` shows how `test.txt` lines are unwrapped (quoted JSON strings).

### Established Patterns
- WebSocket contract `ws://localhost:8080/ws`, envelope `{"topic":"aircraft","data":{"aircraft":[...]}}`, ping/pong. The ws-v1 doc must stay compatible.

### Integration Points
- Phase 2 injector reads `obs.jsonl` + `manifest.json` and writes the same format plus labels.
- Phase 3 host calls `Detector.reset/update` and validates verdicts against the schema.
- Phase 5 relay produces `Observation`s from TCP and publishes verdicts per ws-v1.

</code_context>

<specifics>
## Specific Ideas

- Matthew is new to spoofing detection: every doc in this phase (manifest fields, verdict fields, ws-v1) gets a plain-language sentence explaining why the field exists.
- The `test.txt` conversion must be honest about being about 9 seconds of real traffic with inferred time; its manifest says so.

</specifics>

<deferred>
## Deferred Ideas

- Move `group_10_project-main/cesium_app` to `web/` — needs Matthew's confirmation; do it at the start of Phase 5.
- `adsbt capture` (record the professor's live feed to a `.beast` file plus host receive times) — Phase 5, once host/port are known.
- UDP input, reconnect logic, fake TCP feed — Phase 5.
- `on_tick` / time-decay hook on the plugin Protocol — revisit only if a Phase 4 method needs it (would be a minor version bump, added as optional).
- Surface-position (TC 5-8) decoding — add when a real capture shows ground traffic matters.

</deferred>

<questions_for_matthew>
## Open Questions (non-blocking; defaults above apply until answered)

1. Score direction: trust (1 = trusted) as in D-20, or "spoof likelihood" (1 = spoofed)? Trust matches the globe colors; changing it later is a major version bump.
2. Professor's feed: protocol (Beast 30005 or SBS 30003), host/port, TCP or UDP, verbatim mode, receiver lat/lon, and a 10-30 min raw Beast capture. Phase 1 builds converters for both protocols from fixtures, so nothing blocks on this.

</questions_for_matthew>

---

*Phase: 01-contracts-and-ingest*
*Context gathered: 2026-12-10*
