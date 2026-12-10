<!-- GSD:project-start source:PROJECT.md -->

## Project

**group-11-spoofing-visualization**

A test suite for ADS-B spoofing-detection algorithms, built by UIUC Group 11. Each run ingests standard ADS-B data, injects spoofs while tracking every injected or changed message (the answer key), runs the plugged-in detection algorithm, and scores its detections against the answer key. The algorithms are published methods, each saved as its own plugin and cited config; they are compared on the same suite, and the winner drives a live 3D Cesium globe (fake TCP replay feed first, the professor's receiver later) with trust colors, alerts, and replay.

**Core Value:** Any published spoofing-detection method can be plugged in and objectively, repeatably scored against tracked spoof injections, so the team can pick the best one on evidence and show it working live on the globe.

### Constraints

- **Data source**: Build against a fake TCP feed replaying recorded data until the professor's connection details arrive — avoids blocking on hardware access
- **Legal/safety**: No RF transmission; spoofing exists only as injected data in files and feeds
- **Scope**: Must not overlap Group 9's deliverables
- **Frontend**: Reuse the existing Cesium/Vite globe rather than rewriting it
- **Language**: Python for framework, scenario generator, and detectors (decision from Matthew)

<!-- GSD:project-end -->

<!-- GSD:stack-start source:research/STACK.md -->

## Technology Stack

## Framing

## Recommended Stack

### Core Technologies

| Technology | Version | Purpose | Why Recommended |
|------------|---------|---------|-----------------|
| Python | >=3.12 (3.12.3 present locally) | Whole backend: relay, injector, detectors, eval | Decision already made for injector. 3.12 floor is forced by numpy 2.5.5, scipy 1.18.1 and scikit-learn 1.10.0 (all `requires_python >=3.12`). |
| pyModeS | 3.7.0 (2026-11-11) | Mode S / ADS-B message decoding | Standard Python decoder (TU Delft). v3 is a ground-up rewrite, pure Python wheel, `requires_python >=3.11`. Single `decode(hex)` returns a dict with raw CPR fields (`cpr_format`, `cpr_lat`, `cpr_lon`), `nic_b`, `nuc_p`, `nac_p`, `nic_supplement_a`, `sil`, `nic_baro`, `crc_valid`, velocity, callsign. Measured ~167k msg/s for `decode()` on this machine, so one process is ample for a receiver. |
| asyncio (stdlib) | Python 3.12 | TCP client to dump1090, TCP fake-feed server, event loop | `asyncio.open_connection` / `asyncio.start_server` are enough for raw byte streams. No third-party TCP lib needed. |
| websockets | 17.4 (2026-10-30) | WebSocket server for the globe | Use the new asyncio API: `from websockets.asyncio.server import serve, broadcast` (verified present, `broadcast(connections, message)`). Small, no framework, matches the legacy `ws://localhost:8080/ws` contract. `requires_python >=3.11`. |
| numpy | 2.5.5 | Vector math, seeded RNG, Kalman matrices | Needed by filterpy/scipy anyway. Use `numpy.random.default_rng(seed)` for all injector randomness. |
| filterpy | 2.0.0 (2026-10-26) | Constant-velocity Kalman filter + Mahalanobis gating for the Kalman plausibility detector | Original author (Roger Labbe) published a modernised 2.0.0 after 8 years at 1.4.5 ("Upgraded for modern versions of numpy/scipy", per the GitHub release). I installed it with numpy 2.5.5 and scipy 1.18.1, ran predict/update, and read `kf.mahalanobis`: works. It does not import matplotlib at runtime, though pip installs it as a dependency. Wrap it behind a small `ConstantVelocityTracker` class so it can be swapped for ~40 lines of hand-written numpy. |
| pydantic | 2.14.4 | Schemas for config, dataset manifests, label records, plugin result types | Validates files at the boundary (manifest, labels, scenario configs); gives JSON Schema for free. Do not use it on the per-message hot path (use frozen `@dataclass(slots=True)` there). |
| Typer | 0.29.3 | CLI: `feed-server`, `relay`, `inject`, `eval`, `datasets` | Click-based, type-hint driven. One entry point for every role of the single Python package. `requires_python >=3.11`. |

### Supporting Libraries

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| scipy | 1.18.1 | `scipy.stats.chi2` for Kalman gating thresholds, `scipy.spatial` if needed | Already pulled in by filterpy. Use `chi2.ppf` to turn a false-alarm rate into a Mahalanobis threshold. |
| scikit-learn | 1.10.0 | `roc_auc_score`, `precision_recall_curve`, `roc_curve` for threshold sweeps | Only in the eval extra. Detection rate and FPR per spoof type are plain counts; add sklearn only for ROC/PR curves. |
| matplotlib | 3.11.2 (arrives via filterpy) | Offline ROC / score-timeline figures in eval reports | Eval reports only. Never import in relay or detectors. |
| rich | 15.0.0 | Console tables for eval results and live CLI status | Eval CLI output. Typer integrates with it. |
| orjson | 3.13.0 | Fast JSON encode for WebSocket frames and JSONL | Optional. Only if profiling shows JSON is the bottleneck; stdlib `json` is fine at receiver rates. |
| pyarrow | 26.0.1 | Parquet for large per-message eval outputs | Optional. Only if eval outputs exceed what JSONL/CSV handle comfortably. Not needed for v1. |
| pyproj | 3.8.0 | Precise geodesy | Skip initially. Use numpy haversine + local ENU tangent plane around the receiver; error is negligible for RSSI-vs-distance and plausibility checks. Add only if a detector needs ECEF accuracy. |
| FastAPI + uvicorn | 0.166.0 / 0.56.0 | REST endpoints | Do not add in v1. Replay/scrub commands go over the same WebSocket (`{"type":"seek",...}`, extending the legacy `{"type":"ping"}` protocol). Add only if a real HTTP API (scenario listing, run browsing) is needed. |

### Development Tools

| Tool | Version | Purpose | Notes |
|------|---------|---------|-------|
| uv | 0.13.14 | Env + lockfile + running tools | Commit `uv.lock` for reproducible installs (part of the reproducibility story). Not installed locally; `brew install uv`. Fallback: `python3.12 -m venv` + pip with a pinned `requirements.lock`. |
| hatchling | 1.33.0 | Build backend, `src/` layout, entry points | Needed so `pip install -e .` registers the detector entry-point group. |
| pytest | 9.2.0 | Test runner | `testpaths`, `--strict-markers`, markers `slow`, `network`. |
| pytest-asyncio | 1.5.0 | Tests for relay/feed server | Set `asyncio_mode = "auto"`. |
| hypothesis | 6.170.40 | Property tests | Beast frame encode/decode round-trip with random payloads (forces 0x1A escaping), CPR encode/decode round-trip, CRC-24 parity. |
| pytest-cov | 7.1.0 | Coverage | Optional gate on `detectors/` and `dataset/`. |
| ruff | 0.17.7 | Lint + format | Single tool, replaces flake8/black/isort. |
| mypy | 2.4.1 | Type check | Worth it here: the plugin API is a typed contract (`Protocol`), and pyModeS 3 itself is mypy-strict. |

## Direct Answers to the Questions Asked

### 1. pyModeS version and API for Beast / raw / SBS

- **Use `pyModeS==3.7.0`.** v3 is **not backwards compatible** with v2: the `pms.adsb.callsign(msg)` style is gone, replaced by `decode()`. Most tutorials and Stack Overflow answers are v2; ignore them.
- Per-message API: `decode("8D40058B...")` returns a dict (`df`, `icao`, `crc_valid`, `typecode`, `bds`, plus fields). Batch form `decode([hex...], timestamps=[...])` preserves list length. Bad CRC returns `crc_valid: False` (no exception); bad hex raises `pyModeS.errors.InvalidHexError`.
- Verified fields relevant to detectors: TC 9-18/20-22 give `altitude`, `cpr_format`, `cpr_lat`, `cpr_lon`, `nic_b`, `nuc_p`; TC 19 gives `groundspeed`/`track` (or `airspeed`/`heading`), `vertical_rate`, `nac_v`; TC 31 (BDS 6,5) gives `nic_supplement_a`, `nac_p`, `sil`, `nic_baro`; TC 29 (BDS 6,2) also carries `nac_p`, `nic_baro`, `sil`.
- Public CPR helpers exist: `pyModeS.position.airborne_position_pair(even_lat, even_lon, odd_lat, odd_lon, *, even_is_newer)` and `airborne_position_with_ref(cpr_format, lat_raw, lon_raw, lat_ref, lon_ref)`. These are what a CPR-consistency detector should call.
- **Beast / raw / SBS: pyModeS does not give a usable public parser.** It has a Beast parser only inside the private `pyModeS.cli._source` module, and it returns `(mlat_ticks, hex)` only. **It discards the signal-level byte**, which the RSSI detector needs. There is no SBS parser. Write all three framers ourselves (Beast ~60 lines, SBS ~40 lines).
- **Do not use `PipeDecoder` as the front of the scoring pipeline.** Measured behaviour: it withholds positions until a pairwise-consistent bootstrap cluster locks (the first two even/odd pairs returned `latitude: None`, third pair resolved), silently rejects positions outside a 1500 kt envelope, and scrubs Comm-B fields that fail altitude/velocity cross-checks (`stats`: `position_rejected`, `altitude_mismatch`, `velocity_mismatch`, `bootstrap_held`). Those are exactly the anomalies a spoofing detector wants to see. Use stateless `decode()` and keep CPR/track state in our own engine. Optionally run `PipeDecoder` in parallel as a *baseline detector* to show what a naive decoder-level filter catches (a good eval comparison).
- **Injector needs an encoder, and pyModeS has none.** No `encode`, no CPR encode. Write our own (DF17 assembly, CPR encode, callsign charset, velocity, TC 31). CRC parity is available: `pyModeS.util.crc_remainder(n, 112)` with the 24 parity bits zeroed returns the parity to append (verified: reproduces `D09357` for the known frame). Validate the encoder by round-tripping through `pyModeS.decode()` in tests.
- **License:** pyModeS is GPL-3.0. Fine for a course project; flag if the repo is ever distributed under another license.

### 2. Beast binary framing (verified against dump1090-fa `net_io.c`)

- **Escaping:** any literal `0x1A` inside the body (MLAT, signal, or payload) is sent as `0x1A 0x1A`. Un-escape across the whole body, not just the payload. Resync on an unescaped `0x1A`.
- **Heartbeat:** dump1090 sends `1A 31 00 00 00 00 00 00 00 00 00` (a type-0x31 frame of zeros) when idle. Parser must skip it, and the fake feed server should emit it.
- **Signal byte to dBFS:** dump1090 writes `sig = round(sqrt(mean_power) * 255)` where power is in [0,1]. So `rssi_dbfs = 20*log10(byte/255)` (byte 255 is 0 dBFS, 0 means unknown/none; treat 0 as `None`). The legacy `aircraft.json` `rssi` field (e.g. -28.1) is the same dBFS scale, so recorded snapshots and Beast frames are comparable.
- **MLAT timestamp:** 48-bit counter, 12 MHz free-running for plain dump1090/readsb (wraps about every 6.5 h); radarcape-style receivers use a 1 GHz nanoseconds-since-midnight counter. For live timestamps, use host receive time and use MLAT deltas only to order frames inside one TCP read.
- **Cooked vs verbatim (important to ask the professor):** dump1090-fa's default port-30005 output is "cooked": it drops 2-bit-corrected messages and messages from not-yet-reliable aircraft. A ghost aircraft's first frames may never reach us. `--net-verbatim` gives all frames. The injector/feed server should be able to emit either.
- Ports (dump1090-fa defaults): 30001 raw in, 30002 raw out, 30003 SBS out, 30004/30104 Beast in, **30005 Beast out**.

### 3. SBS 30003 (BaseStation) limits (verified in `modesSendSBSOutput`)

- CSV lines `MSG,<type>,1,1,<ICAO>,1,date,time,date,time,callsign,alt,gs,track,lat,lon,vrate,squawk,alert,emerg,spi,onground`, CRLF terminated. Types 1 (ident), 3 (airborne position), 4 (velocity), 5/6/7/8 (surveillance/all-call).
- **No RSSI, no NIC/NACp, no raw CPR fields, positions already CPR-decoded by dump1090.** dump1090 also only emits for tracked, "reliable" aircraft and never forwards 2-bit-corrected frames.
- Consequence for the roadmap: **Beast (30005) is the primary protocol** and the only one that supports the RSSI, CPR, and NIC/NACp detectors. SBS can only support Kalman plausibility (and duplicate-ICAO only weakly). Detectors must declare required capabilities (see plugin API) so SBS feeds mark the others "not applicable" instead of scoring wrongly.

### 4. asyncio TCP / WebSocket

- TCP in: `asyncio.open_connection(host, port)` with a read loop, reconnect with capped exponential backoff, and a bounded `asyncio.Queue` (drop-oldest and count drops rather than blocking the socket).
- Fake feed server: `asyncio.start_server`, one writer per client, paced by recorded timestamps with a `--speed` multiplier. Runs as a **separate process** so the relay connects over real TCP exactly as it will to the professor's receiver.
- WebSocket out: `websockets` 17.4 `serve` + `broadcast`. Keep the legacy envelope `{"topic":"aircraft","data":{"aircraft":[...]}}` and `{"type":"ping"}`/`pong`, and add topics (`alerts`, `trust`). Emit aircraft.json-shaped records (`hex`, `lat`, `lon`, `alt_baro`, `track`, `gs`, `rssi`, `nac_p`, ...) plus a `trust` object, so the existing `app.js` keeps working (it reads `hex`, `lat`/`lon`, `alt_geom ?? alt_baro`, `track`).
- Serve only path `/ws` (use `process_request` to 404 others) to match the legacy client.

### 5. Kalman filter libraries

- **Use filterpy 2.0.0** behind a wrapper. State in a local ENU frame around the receiver `[e, n, ve, vn]` (altitude tracked separately with a 2-state filter). Constant-velocity model, rebuild `F` and `Q` from the actual `dt` each update (positions arrive irregularly), `filterpy.common.Q_discrete_white_noise`. Plausibility signal is the normalized innovation squared / `kf.mahalanobis` compared to a `scipy.stats.chi2` threshold, plus a hard max-speed bound.
- It is single-maintainer and only just revived (49 open issues), so keep it replaceable. A hand-rolled numpy CV filter is a legitimate drop-in; the wrapper interface makes that a one-file change.
- Not recommended: **Stone Soup 1.9.1** (full tracking framework, large dependency tree, wrong abstraction level here), **pykalman 0.11.2** (batch/EM oriented, awkward for per-aircraft online updates and gating), **filterpy 1.4.5** (the 2018 line; do not pin it).

### 6. Recording formats

| Artifact | Format | Why |
|----------|--------|-----|
| Raw frame recording (canonical) | **JSONL**, optionally gzip: `{"t": 1765380000.123, "hex": "8D40...", "rssi": -28.1}` | Human-diffable, trivially streamed, same `timestamp,hex` idea pyModeS's `modes decode --file` accepts, carries RSSI that plain hex logs lose. Stdlib only. |
| Wire format for feed server | Beast binary (and SBS text) generated on the fly from JSONL | Keeps one canonical on-disk format; feed server converts (dBFS back to the signal byte, `t` to a 12 MHz MLAT counter, escapes 0x1A). |
| Optional raw capture | `.beast` file (tee of the raw socket bytes) | Lossless capture from the professor's feed; importer converts to JSONL. |
| Legacy snapshots | aircraft.json JSON lines (`test.txt`, 1627 lines) | Usable for Kalman/RSSI/NIC-NACp detectors in "snapshot" mode; **cannot** support CPR or duplicate-ICAO because there are no raw frames and no timestamps. |
| Ground-truth labels | Separate sidecar `labels.jsonl` | Keeps `frames.jsonl` looking like real data so detectors cannot peek at labels. |
| Dataset manifest | `manifest.json` (pydantic model, versioned) | Source recording sha256, injector version, seed, scenario params, counts per label, created-at, git sha. |
| Run outputs | `runs/<ts>-<gitsha>-<dataset>/config.json`, `metrics.json`, `per_message.jsonl` (parquet only if large) | Reproducible, diffable, no tracking server. |

### 7. Plugin API and test runner (the framework core)

- **Detector contract:** a `typing.Protocol` (typed by mypy) with: `name`, `requires` (set of capabilities such as `"rssi"`, `"raw_cpr"`, `"nic_nacp"`, `"position"`), `update(event) -> DetectorResult | None`, `reset()`. `DetectorResult` carries `score` in [0,1], `reasons: list[str]`, and structured `evidence`. Events are frozen slotted dataclasses (`FrameEvent`, `SnapshotEvent`).
- **Event-time, no wall clock inside detectors.** Engine passes `t` from the frame. Same engine code runs live, in replay, and in eval; that is what makes the eval numbers meaningful for the live system.
- **Discovery:** stdlib `importlib.metadata.entry_points(group="adsbtrust.detectors")` for installed detectors, plus `--detector path/to/file.py:ClassName` via `importlib` for quick student plugins. Built-in five detectors register through the same entry-point group, so they are exercised as ordinary plugins.
- **Fusion is also pluggable:** a separate `Aggregator` combines per-detector results into the trust score and its reasons (weighted min / noisy-OR; configurable).
- **Config:** TOML via stdlib `tomllib`, validated by pydantic. No YAML dependency.
- **Scenarios:** a scenario is a pydantic model (spoof type, targets, start/end, parameters) and a dataset build is `recording + scenarios + seed -> frames.jsonl + labels.jsonl + manifest.json`.
- **Reproducibility rules:**
- **Metrics (own code, plain numpy):** per spoof type detection rate (TP/(TP+FN)), per-aircraft and per-message false-positive rate on benign traffic, time-to-detection (seconds from first spoofed frame to first alert), threshold sweeps with sklearn AUC when wanted. Decide the unit of labeling early: label per message, aggregate to per aircraft.

### 8. Should relay + scoring be one Python service?

- Receiver rates (hundreds of msg/s) are ~2 orders of magnitude below measured decode throughput, so there is no performance reason to split.
- Splitting adds serialization, clock sync, and a second protocol to debug, and weakens the test story (eval must run the exact same engine).
- Layout: `core/` (events, decode wrapper, trackers, detector Protocol, aggregator; no I/O), `detectors/`, `dataset/` (encoder, injector, scenarios, manifest), `eval/` (runner, metrics, reports), `adapters/` (beast/sbs framers, TCP client, feed server, WebSocket server, replay driver), `cli.py`.
- Process roles from the same package: `feed-server` (fake dump1090; separate process), `relay` (TCP or file in, engine, WebSocket out), `eval` (offline, no network).
- **Replay scrubbing:** during live and replay, also write the engine's output stream (trust per aircraft over time, alerts) to a session JSONL. The globe's scrub reads that log rather than re-running detectors from t=0.
- Keep the engine single-threaded inside the asyncio loop. If a detector ever gets heavy, move only that detector to a `ProcessPoolExecutor`; do not restructure into microservices.

### Frontend (no new libraries for v1)

## Installation

# one-time

# project (pyproject.toml, src layout, hatchling backend)

# dev

## Alternatives Considered

| Recommended | Alternative | When to Use Alternative |
|-------------|-------------|-------------------------|
| Hand-written Beast/SBS framers | pyModeS private `cli._source` parser | Never for scoring: private API and it drops RSSI. Fine only for a throwaway `modes live` sanity check. |
| Stateless `decode()` + own CPR/track state | `PipeDecoder` | Only as an extra baseline detector in eval. |
| filterpy 2.0.0 (wrapped) | Hand-rolled numpy CV Kalman | If filterpy's matplotlib dependency or single-maintainer risk bothers the team; 40 lines, trivially unit-tested. |
| websockets 17.4 | FastAPI/uvicorn or aiohttp 3.14.5 | When REST endpoints (dataset browser, run results) are required. Not needed while WS commands suffice. |
| stdlib entry points + file-path import | pluggy 1.7.0 | If detectors need to hook into many lifecycle points. Overkill for a single `update()` contract. |
| JSONL + manifest files | DVC 3.67.1 / MLflow 3.18.1 | If recordings exceed ~100 MB or many people compare runs. A tracking server is unnecessary for a course project. |
| TOML + pydantic | YAML | If non-Python users hand-edit large scenario files. |
| numpy haversine / local ENU | pyproj 3.8.0 | If a detector needs sub-metre geodesy. |
| JSONL canonical recording | Parquet via pyarrow 26.0.1 | If a dataset exceeds millions of frames and load time matters. |

## What NOT to Use

| Avoid | Why | Use Instead |
|-------|-----|-------------|
| pyModeS 2.x (`pms.adsb.*`, `pip install "pyModeS<3"`) | Old function-per-field API, different field names; v3 replaces it on the same slot and old tutorials will mislead | pyModeS 3.7.0 `decode()` |
| `PipeDecoder` as the scoring front end | Bootstrap-holds and rejects exactly the anomalous positions/velocities we need to observe | Stateless `decode()` + own state |
| SBS-only ingestion for the full detector set | No RSSI, NIC/NACp, or raw CPR; dump1090 pre-filters to reliable tracked aircraft | Beast 30005 (verbatim if possible) |
| Wall-clock `time.time()` inside detectors | Breaks replay and eval determinism | Event timestamp passed by the engine |
| Unseeded `random` / global `np.random` | Non-reproducible datasets | `np.random.default_rng(seed)` stored in the manifest |
| Stone Soup, pykalman | Wrong weight/abstraction for per-aircraft online CV filtering | filterpy (wrapped) or hand-rolled |
| Two separate services for relay and scoring | Extra serialization and clock problems, weaker eval fidelity | One package; pure-library engine |
| Node `dummy-dump1090-server.js` + `test.txt` as the long-term feed | Replays decoded snapshots over WS; cannot exercise TCP, Beast, CPR, or duplicates | Python fake TCP feed server replaying raw JSONL |
| React or other frontend frameworks for this milestone | Existing app is vanilla Cesium; rewrite is out of scope | Extend `app.js` |

## Stack Patterns by Variant

- Full detector set is available; write recordings as JSONL with RSSI.
- Ask for verbatim mode so ghost aircraft are not pre-filtered.
- Only Kalman (and weak duplicate-ICAO) are live-capable; other detectors report "not applicable".
- Recordings for the CPR/RSSI/NIC-NACp detectors must come from elsewhere (Beast capture or injector-synthesised frames).
- `asyncio.DatagramProtocol`; Beast framing still applies per datagram stream, but do not assume frames align with datagrams. Confirm with the professor early (host, port, protocol are still unknown).
- Synthesise baseline traffic with the same encoder the injector uses (benign flights along great-circle tracks), plus RSSI modelled from distance. Mark such datasets `source: synthetic` in the manifest so eval results are not mistaken for real-world performance.

## Version Compatibility

| Package A | Compatible With | Notes |
|-----------|-----------------|-------|
| numpy 2.5.5 / scipy 1.18.1 / scikit-learn 1.10.0 | Python >=3.12 | Sets the project floor at 3.12. |
| filterpy 2.0.0 | numpy 2.5.5, scipy 1.18.1 | Smoke-tested (predict/update/mahalanobis). `requires_python` is unspecified on PyPI, so pin and test. |
| pyModeS 3.7.0 | Python >=3.11; pure-Python wheel | No compiled extension; `textual` only for the optional `[tui]` extra. |
| websockets 17.4 | Python >=3.11 | Use `websockets.asyncio.server`, not the legacy module path. |
| pytest-asyncio 1.5.0 | pytest 9.2.0 | Use `asyncio_mode = "auto"`. |
| pyproj 3.8.0 (if added) | Python >=3.12 | Matches the project floor. |

## Open Items for Roadmap (low confidence)

- Professor's feed host/port/protocol and cooked-vs-verbatim setting (blocks live Beast work, not development).
- Source of real raw recordings. I found no public labeled ADS-B spoofing dataset in Beast/JSONL form (results were IQ captures or trajectory-level anomaly sets); plan on recording the professor's feed and injecting. LOW confidence that nothing suitable exists; searches were shallow.
- Exact numbers for the RSSI-vs-distance model (receiver antenna, dBFS scaling) require real data; treat as a calibration step inside that detector's phase.
- Throughput figures were measured only for pyModeS decoding; the full engine (Kalman for hundreds of aircraft) has not been benchmarked.

## Sources

- PyPI JSON API (pypi.org/pypi/<pkg>/json) for every version above, queried 2026-12-10. HIGH.
- pyModeS 3.7.0 README (PyPI) and the installed package source (`_pipe.py`, `_pipe_validation.py`, `cli/_source.py`, `util.py`, `position/`), run locally in a scratch venv. HIGH.
- dump1090-fa `net_io.c` and `dump1090.c` (github.com/flightaware/dump1090, master): Beast writer/reader, signal encoding, cooked vs verbatim, SBS field construction, default ports. HIGH.
- Mode-S Beast data output formats (wiki.jetvision.de/wiki/Mode-S_Beast:Data_Output_Formats): frame types and escape rule. MEDIUM (search snippet only, cross-checked with source above).
- github.com/rlabbe/filterpy release v2.0.0 and commit history (Oct 2026). HIGH for existence and recency, MEDIUM for long-term maintenance.
- websockets documentation (websockets.readthedocs.io) for the asyncio `serve`/`broadcast` API; signature verified locally on 17.4. HIGH.
- Legacy repo files: `group_10_project-main/cesium_app/package.json`, `src/dummy-dump1090-server.js`, `src/app.js`, `src/test.txt`. HIGH.
- Project-specific judgment (single-service layout, plugin mechanism, JSONL+manifest datasets): MEDIUM.

<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->

## Conventions

Full text: `.planning/CONVENTIONS.md`.

- **Cite everything (Matthew, 2026-12-10).** Every algorithm, format, library choice, data set and external fact has a source. Work reused from previous class groups is credited by name in `CREDITS.md` and next to where it is used: Group 10's Hesperus (`group_10_project-main/`, MIT, (c) 2025 Derek Warner; team Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan) supplies `test.txt`, the Cesium globe and the WebSocket protocol. Modules implementing a published format or method carry a `Sources:` docstring section; method configs (Phase 4) carry a citation block. New dependencies go in `CREDITS.md`.
- Unit tests for every component; CI enforces >= 90% coverage.
- Event time only, no wall clock in detectors/converters/manifests; reruns are byte-identical.
- Unknown values are omitted, never zero-filled.
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->

## Architecture

Architecture not yet mapped. Follow existing patterns found in the codebase.
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->

## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, `.github/skills/`, or `.codex/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->

## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:

- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->

## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
