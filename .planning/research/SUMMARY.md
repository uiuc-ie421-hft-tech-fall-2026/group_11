# Project Research Summary

> Note (2026-12-10): the `legacy/` folder referenced below is now `group_10_project-main/`.

**Project:** group-11-spoofing-visualization (testing framework for ADS-B spoofing-detection algorithms)
**Researched:** 2026-12-10
**Confidence:** MEDIUM (stack and feed facts HIGH; detector efficacy, RSSI, and the professor's feed unknown)

## Executive Summary

This is a test bench, not a detector. A deterministic harness replays labeled scenarios through pluggable detectors and reports detection rate, false alarms per aircraft-hour, time-to-detect, and ROC per spoof type. Spoof injection only manufactures labeled data. The five named detectors (Kalman, RSSI, CPR, duplicate ICAO, NIC/NACp) are reference plugins that prove the framework and give baselines. The globe shows whichever algorithm's output the user selects, live or from a stored run. The literature uses the same method: inject attacks into authentic traffic, label by construction, report per-type detection and false-alarm rates. FEATURES.md predates the reframe; its "detector + trust score" P1 items become plugin-contract and reference-plugin items, and its injector, label, and metrics items become the core product.

Recommended approach: one Python 3.12+ package with a pure, event-time, label-blind pipeline library and three drivers (batch runner, asyncio streaming server, tests). Detectors implement a typed Protocol: they declare capabilities, take a canonical observation, and return a 0..1 score with coded reasons and evidence. A shared alert policy, not the plugins, decides when to alert. Scenarios are offline transforms (recording + attack spec + seed → obs, sidecar labels, manifest). Ground truth joins to detector output only in the evaluator, by (ICAO, time interval). Beast (port 30005) is the target wire format because only it carries raw CPR frames and RSSI. We write our own Beast/SBS framers and frame encoder, and use pyModeS 3.7.0 stateless `decode()` only. The existing Cesium globe is extended, not rewritten.

The biggest risks are to the measurements, not the detectors: circular evaluation, label leakage, wall-clock or label access inside plugins, plugin API churn, and overfitting to a small synthetic suite. The largest external unknowns are the professor's feed and the lack of any raw Beast recording. `test.txt` is about 10 s of decoded snapshots with no timestamps, so it supports plumbing tests only.

## Key Findings

### Recommended Stack (HIGH)

- Python >=3.12 (forced by numpy 2.5.5, scipy 1.18.1, scikit-learn 1.10.0)
- pyModeS 3.7.0: no public Beast/SBS parser and no encoder; do not use `PipeDecoder` as the front end, it hides anomalies detectors need
- asyncio + websockets 17.4; keep `/ws` path and legacy envelope
- numpy `default_rng`; filterpy 2.0.0 wrapped (replaceable by ~40 lines of numpy)
- pydantic, Typer, TOML config, uv + hatchling, pytest + hypothesis, ruff, mypy
- scikit-learn only in an eval extra
- Recording format: JSONL with sidecar labels and manifest; committed datasets and `uv.lock` are the source of truth, not "re-run the seed"
- No new frontend libraries

### Expected Features

**Must have:** plugin interface + testkit; deterministic runner; scenario generator (ghost, altered path, replay, duplicate ICAO) with seeded per-message and per-attack labels plus clean scenarios; per-detector, per-type report with comparison; Kalman and dup-ICAO reference plugins; fake TCP feed, relay, WS; globe colored by selected detector; alerts panel with reasons; replay.

**Should have:** magnitude sweeps and attacker-tier axis; coverage matrix; ROC/PR; Wilson CIs; RSSI, NIC/NACp, CPR plugins; truth overlay; trust timeline. Promote gradual-drift attack into the first injector (passes dump1090's speed gate, honestly shows where Kalman fails).

**Defer:** GNSS rollup, baro/geo altitude check, ML baseline, out-of-process plugins, MLAT.

**Anti-features:** RF transmission, multilateration, DL as the engine, jamming, Group 9 scope.

### Architecture Approach

One pipeline, three drivers. Import rules enforced in CI: injector never imports detectors, detectors never see recordings or labels, evaluator reads run-dir files only. Plugins are fault-isolated; capability gating gives `na` and `warming` statuses that never count as a pass. WS sends a `verdicts` map per aircraft as full 1 Hz snapshots keyed by `track_id`, so duplicate-ICAO attacks do not collapse into one entity. A frame log doubles as replay and run viewer.

Components: plugin API and host; scenario layer and injector; tracker and shared alert policy; batch runner and evaluator; adapters and feedsim; `trustd` and web.

### Critical Pitfalls

1. **Circular evaluation** — attacker tiers T0-T3, magnitude sweeps, "undetectable" cells, one blind-authored scenario
2. **Label leakage** — transplant real statistics, sidecar labels, leakage probe as a failing test
3. **Plugin API churn and capability mismatch** — define contract after the event model is real, then freeze and semver; typed optionals, `t_data`/`t_recv`, closed reason-code enum, "not evaluable" statuses
4. **Wrong time base / non-reproducibility** — event time and injected clock, tolerate `dt<=0`, reset on loops, byte-identical reruns
5. **Overfitting and misleading metrics** — dev/test split by recording and seed; CIs, FP per aircraft-hour, time-to-detect, coverage; `always_trust` must score 0%, `random` near chance

## Implications for Roadmap

Suggested 8 phases:

1. **Contracts, canonical events, skeleton** — schemas, plugin Protocol v1, label/manifest formats, `convert` for `test.txt` (synthetic time, flagged), WS protocol doc, uv project, import-linter CI, legacy baseline commit then move to `web/` (needs user confirmation). In parallel: ask the professor for protocol, host, port, verbatim mode, receiver lat/lon, a 10-30 min Beast capture.
2. **Scenario generator and labeled suites** — four attacks + drift tier, attacker RF model with tiers, sidecar labels, manifests, dev/test suites with hard negatives, leakage probe, byte-identical rerun test.
3. **Batch runner, evaluator, baselines** — pipeline, plugin host, shared alert policy, run dirs, metrics with Wilson CIs, ROC, `always_trust`/`random` baselines. Must precede real detectors.
4. **Reference detectors under eval** — Kalman, dup_icao, integrity, RSSI with fitted baseline, `ensemble`, authoring guide. CPR deferred to phase 7.
5. **Live pipe and globe** — Python feedsim (separate process, real Beast escaping), adapters, tracker, `trustd`, `web/` refactor (event-time sampling, `track_id` keys), algorithm selector, discrete trust bands with grey unknown, alerts panel. Can start with mock verdicts after phase 1.
6. **Replay and run viewer** — frame log, play/pause/seek, truth overlay (never live), detector compare, batch/stream parity test.
7. **Raw frame path and CPR** — Beast + pyModeS glue, raw-frame injector (CRC-24, CPR encode, round-trip validated), `cpr` detector. Pull earlier if a capture arrives.
8. **Real feed hookup and hardening** — config switch, capability auto-detect, backpressure, localhost bind, SYNTHETIC marker.

### Research Flags

Needs deeper research: phase 2 (attacker model/tiers, metric sign-off on grace window, dup-ICAO credit, FPR denominator), phase 4 (dup-ICAO track splitting, RSSI fit, Kalman maneuvers), phase 7 (raw injector, CPR rules), phase 8 (professor's protocol, Beast clock rate, UDP vs TCP).

Standard patterns, skip research: phases 1, 3, 5, 6. For phase 5, run a 1000-aircraft Cesium load test early.

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | PyPI-verified versions, local smoke tests, dump1090-fa source; plugin mechanism and single-service layout are MEDIUM judgment calls |
| Features | MEDIUM | Taxonomy and metrics concordant across papers; RSSI and fusion thin; written pre-reframe |
| Architecture | MEDIUM-HIGH | From legacy code and PROJECT.md; raw injector and professor's feed LOW |
| Pitfalls | MEDIUM | Measured data and source reads HIGH; tuning/eval advice is domain knowledge |

**Overall confidence:** MEDIUM

### Gaps to Address

- Professor's feed: protocol, host/port, TCP vs UDP, cooked vs verbatim, receiver lat/lon and gain
- No raw Beast recording; CPR, timing, Kalman tuning blocked until one exists; synthetic baseline must be flagged
- `test.txt` is weak data (~10 s, no timestamps, 93 aircraft with positions, no duplicates)
- RSSI efficacy unknown; check rssi correlates with range on real data first
- No literature standard for fusion weights
- Plugin audience unknown (sizes authoring-guide investment)
- `legacy` → `web/` move needs confirmation
- Full-engine throughput unbenchmarked
- Origin of `dlat`/`dlon`/`ELU` fields unknown
- Latent `coneEntity` bug in legacy `app.js` should not be copied

## Sources

- **HIGH:** dump1090-fa source (`net_io.c`, `track.c`, `README-json.md`), PyPI metadata and local smoke tests, legacy repo files, mode-s.org, Jetvision Beast docs
- **MEDIUM:** Ngamboe 2025, Leonardi and Sirbu 2021, Baege 2023, ICAO APAC CPR papers, Mendeley injection dataset, readsb docs, pyModeS README, Cesium blogs
- **LOW:** Strohmeier single-receiver work, Trust the Crowd, Stanford/Aireon GNSS, GhostBuster (search-summary level; verify numbers before citing)

---
*Research completed: 2026-12-10*
*Ready for roadmap: yes*
