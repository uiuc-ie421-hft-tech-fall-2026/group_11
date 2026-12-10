# Feature Research

> Note (2026-12-10): the `legacy/` folder referenced below is now `group_10_project-main/`.

**Domain:** ADS-B spoofing detection + labeled spoof test-suite generation + live trust visualization (single-receiver, software-only, university project)
**Researched:** 2026-12-10
**Confidence:** MEDIUM overall (attack taxonomy and metrics: HIGH, multiple concordant papers; RSSI and fusion-scoring specifics: LOW-MEDIUM, thin literature; all findings from WebSearch/WebFetch snippets, no Context7 or full-paper reads)

## How the Domain Works (context for requirements)

**Literature pattern.** Almost every ADS-B spoofing paper follows the same shape: (1) take authentic traffic (OpenSky Network state vectors or raw sensor data, because ADS-B has no authentication and real attacks are rarely captured), (2) inject synthetic attacks in software, labeled by construction, (3) run a detector, (4) report detection rate and false-alarm rate per attack type. This project's "inject into recordings plus ground-truth labels plus per-type detection/FP report" is the standard methodology, not a novelty. Baege et al. (OpenSky Symposium 2023) found no clear evidence of widespread malicious spoofing in eight months of OpenSky data, so every study relies on simulated attacks.

**Standard attack taxonomy** (survey-style threat catalogue; categories vary slightly by paper):

| Attack | What it is | In this project's injector? |
|--------|-----------|-----------------------------|
| Ghost aircraft injection | Fabricate a non-existent aircraft with a plausible simulated trajectory | YES (requested) |
| Virtual trajectory modification / position falsification | Existing aircraft reports shifted or altered path | YES ("altered paths") |
| Replay | Re-broadcast previously recorded messages of a real aircraft, unmodified | YES (requested) |
| Aircraft spoofing / masquerade / duplicate ICAO | Transmit under another (real) aircraft's ICAO address | YES (requested) |
| Velocity drift / gradual field modification | Slowly shift altitude, speed or heading so each step looks plausible (Mendeley dataset label 3; Ngamboe et al. 2025 use +82 ft, +1.9 kt, +1 deg per message) | RECOMMENDED as a difficulty tier of altered paths |
| Ghost flooding | Many ghosts at once to saturate the display | Cheap variant of ghost injection (just N ghosts) |
| Aircraft disappearance / jamming / RF flooding | Delete or drown out real messages | NO (RF/physical-layer, out of scope) |

**Standard detector signal families** (what the literature uses, mapped to the five planned detectors):

| Signal family | Literature status | Fit to this project |
|---------------|-------------------|---------------------|
| Kinematic plausibility (Kalman/EKF innovation, max speed/accel/turn rate, position jump limits) | Most common single-receiver method; Kalman works well on crude attacks but degrades sharply when attacks closely mimic authentic data (Price et al.) | Planned. Core detector. |
| CPR global/local decoding reasonableness (DO-260B) | Specified in the standard; a JPN ICAO working paper simulation reports 99.81% detection at a 5% designed false-alarm rate; e.g. 6 NM jump limit within 30 s | Planned. Needs raw frames. |
| Received signal strength (RSS) vs claimed distance | Used as a feature in ML datasets (Mendeley set has RSS + Doppler) and single-receiver physical-layer IDS (Strohmeier, Oxford, "detects attackers within 40 s"); accuracy depends heavily on channel conditions. Thin literature. | Planned. Expect it to be the weakest/noisiest detector; frame it as supporting evidence. |
| Duplicate ICAO / identity conflict (same address, physically incompatible tracks or interleaved inconsistent streams) | Standard for the masquerade attack | Planned. |
| Self-reported integrity (NIC, NACp, NACv, SIL) | Primarily used for GNSS-interference detection (Aireon, Stanford ION 2026), not as spoof detectors. Trivially forgeable by an attacker who simply sets high NIC. | Planned. Treat as a low-weight "context" signal and a GNSS-anomaly indicator, not proof. |
| Multilateration / TDOA / location verification | The strongest known defense (TU Delft: spoof detectable at roughly 0.75-2 km separation; Strohmeier lightweight verification; "Trust the Crowd" NDSS 2021 >95% detection) but needs 3-4+ synchronized receivers | NOT feasible: single receiver. Anti-feature. |
| ML classifiers (DNN, LSTM encoder-decoder, xLSTM/transformer, random forest) | Dominant in recent papers (99.05% detection rate on Mendeley injection dataset; xLSTM F1 98.9% on gradual attacks) | Opaque, needs training data; conflicts with "human-readable reasons". Defer. |

**Closest existing tools** (so "differentiating" is judged honestly): Fly Catcher (ANG13T, Raspberry Pi + dump1090 + neural net, radar display, no reported accuracy or labeling method); gpswise.aero / rfi.stanford.edu (flag GNSS spoofing from large position jumps in ADS-B, no altitude or quality checks per Stanford ION 2026); "Trust the Crowd" research code (needs 3+ sensors). None found offers a per-aircraft explainable trust score on a 3D globe plus a labeled spoof-suite harness. That combination is the project's niche.

## Feature Landscape

### Table Stakes (Users Expect These)

For a university project evaluated on "does the detector work and can you prove it", missing these makes the project feel incomplete.

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| Spoof injector: ghost aircraft | Canonical attack in every paper | LOW-MEDIUM | Generate a plausible trajectory (constant-velocity/turning legs), unique ICAO, realistic altitude/speed. Spawn inside receiver range. |
| Spoof injector: altered path / position falsification | Canonical "trajectory modification" | MEDIUM | Take a real aircraft, offset or rotate its track from time T onward. Parameterize magnitude (km) to enable difficulty sweeps. |
| Spoof injector: replay | Canonical; hardest for pure plausibility checks | MEDIUM | Replay a recorded track later, or time-shifted/offset onto a different ICAO. Pure same-ICAO verbatim replay is undetectable by plausibility alone (only duplicate-ICAO overlap or CPR/timing catches it) and the harness should say so. |
| Spoof injector: duplicate ICAO | Aircraft masquerade attack | MEDIUM | Inject a second track using a real aircraft's ICAO while the real one is also present. |
| Ground-truth label file per injected message/aircraft | Defines the labeled suite; core value | MEDIUM | Per-message AND per-aircraft labels, attack type, start/end time, parameters, seed. Without per-message labels you cannot compute time-to-detect. |
| Reproducible suite (seeded, scripted) | Researchers publish reproducible sets | LOW | Seed + config file generates identical suite. Emit multiple scenarios per attack type at several magnitudes. |
| Benign baseline run | FPR is meaningless without it | LOW | Run detectors over the unmodified real recording; any flag there is a false positive (treat the real data as benign, per the OpenSky finding that real spoofing is rare; note this as an assumption). |
| Kalman plausibility detector | Standard kinematic check | MEDIUM | Innovation/Mahalanobis gating on position+velocity; plus hard limits (max speed, accel, turn rate, impossible jumps). Report normalized innovation. |
| Duplicate ICAO detector | Identity check | LOW-MEDIUM | Flag when one ICAO has two position tracks incompatible with a single airframe (implied speed > limit, interleaved divergent streams). |
| CPR consistency detector | Standard DO-260B reasonableness test | MEDIUM-HIGH | Needs raw Beast/raw frames, not aircraft.json. Global vs local decode agreement, odd/even pair validity, jump limit. Use pyModeS or equivalent to decode. |
| RSSI vs distance detector | Planned physical-layer check | MEDIUM | Fit an empirical RSS-vs-range envelope per receiver from benign data; flag large residuals. Needs recorded RSSI (aircraft.json has `rssi`; SBS 30003 does not; Beast carries a signal-level byte). |
| NIC/NACp/SIL sanity detector | Planned integrity signal | LOW | Flag missing, degraded, or inconsistent values (e.g. NIC high but position erratic, sudden drop vs aircraft history). Low weight. |
| Per-aircraft trust score (0-1 or 0-100) fusing detectors | Core value | MEDIUM | Start with a transparent weighted/min-based combination, not a learned model. Time-decaying so aircraft can recover. |
| Reasons attached to every score | Core value, project differentiator vs ML tools | LOW-MEDIUM | Each detector emits (id, penalty, human string, evidence values). Score = f(reasons) so reasons are always consistent with the number. |
| Evaluation harness: detection rate and false-positive rate per spoof type | Literature-standard output; stated requirement | MEDIUM | Confusion matrix per attack type at a chosen threshold; per-aircraft granularity at minimum. |
| Trust-colored globe | Core visualization requirement | LOW-MEDIUM | Reuse Cesium app; color entities by score (green/amber/red), plus a colorblind-safe ramp. Labels with ICAO + score. |
| Alerts panel with reasons | Core requirement | LOW-MEDIUM | List flagged aircraft, severity, reasons, timestamp; click to fly to aircraft on globe. De-duplicate (alert on state change, not every update). |
| Live feed pipeline (TCP -> relay -> WebSocket) with fake feed server | Stated requirements; enables everything live | MEDIUM | Prerequisite for all live scoring. Fake server replays recordings (including injected suite) on dump1090 ports. |
| Replay / scrub of a recorded or spoofed session | Stated requirement | MEDIUM | Needs timestamped recording and deterministic scoring so replay reproduces scores. |

### Differentiators (Competitive Advantage)

Features that make this stand out against Fly Catcher-style demos and typical coursework. Align with Core Value (explainable trust, proven against a labeled suite).

| Feature | Value Proposition | Complexity | Notes |
|---------|-------------------|------------|-------|
| Detection-vs-spoof-magnitude curve (difficulty sweep) | Shows where each detector breaks (the TU Delft papers report 0.75-2 km thresholds; Kalman degrades on subtle attacks). Strongest "proven" evidence. | MEDIUM | Injector parameterizes offset/drift rate; harness plots detection rate against magnitude. Cheap once injector is parameterized. |
| Per-detector ablation / coverage matrix (attack type x detector) | Demonstrates why five detectors exist, which attack each catches. Natural, honest result: no single detector catches everything. | LOW-MEDIUM | Output of the harness; one table/heatmap. High value for the report. |
| Time-to-detect metric | Real-time relevance: how many seconds after attack onset is the alert raised. Most coursework only gives accuracy. | MEDIUM | Requires per-message labels with attack-onset timestamps. |
| ROC / precision-recall curve over trust threshold | Threshold-independent comparison; standard in literature | LOW-MEDIUM | Sweep score threshold; AUC per attack type. |
| Ground-truth overlay on globe in eval/replay mode | Show injected truth (hidden in live mode) next to detector verdict; visually exposes misses and false alarms | MEDIUM | Toggle in replay. Big demo value. |
| Trust timeline per aircraft (score over time with reason annotations) | Explains why trust dropped and when; pairs well with replay scrubbing | MEDIUM | Small sparkline/chart in a side panel. |
| Gradual (velocity drift) attack tier | Matches the hard case in recent literature (Ngamboe 2025); shows Kalman limits | LOW-MEDIUM | One extra injector mode. Also gives an honest "detector fails here" result. |
| Stale/context-aware reasons including GNSS-anomaly hint from NIC/NACp trends | NIC/NACp drops across many aircraft near one area indicate GNSS interference, not spoofing; Aireon/Stanford use exactly this | MEDIUM | Optional regional rollup; distinguishes "unreliable position source" from "forged message". |
| Barometric vs GNSS altitude divergence check | Stanford ION 2026 says visualization tools lack altitude checks | MEDIUM | Only if the feed provides both (`alt_baro` and `alt_geom` exist in aircraft.json). Cheap extra signal. |

### Anti-Features (Commonly Requested, Often Problematic)

| Feature | Why Requested | Why Problematic | Alternative |
|---------|---------------|-----------------|-------------|
| RF transmission of spoofed signals | "Realistic" testing | Illegal on 1090 MHz; already out of scope | Software-only injection into files/TCP feed |
| Multilateration / TDOA location verification | Strongest published detector | Needs 3-4+ time-synchronized receivers; single professor-owned receiver | Document as the known limitation and future work; use single-receiver signals |
| Deep learning classifier (LSTM/xLSTM/transformer) as the trust engine | Dominant in recent papers; impressive numbers | Opaque (conflicts with human-readable reasons), needs large labeled training data, easy to overfit to your own injector (self-fulfilling 99%) | Transparent rule/statistical detectors first; optionally a small ML baseline in the harness for comparison, clearly secondary |
| Claiming high detection numbers on self-generated attacks as proof of real-world efficacy | Looks good | Circular: detector tuned to injector artifacts. E.g. if the injector synthesizes RSSI from the claimed position, the RSSI detector passes trivially; if it CPR-encodes perfectly, CPR check cannot fail | Model attacker honestly (ground transmitter with RSSI independent of claimed position); report limits; include a naive and a careful injector level |
| Jamming / flooding / aircraft-disappearance simulation | Appears in taxonomy | Physical-layer or availability attacks; not detectable via per-aircraft trust scoring of received data | List as out of scope; ghost flooding (many ghosts) is the in-scope analogue |
| Cryptographic ADS-B authentication | Fixes root cause | Requires protocol overhaul; not deployable or testable on dump1090 feeds | Mention in report only |
| Overlap with Group 9 (low-latency decoder, latency benchmarks, camera fusion) | Related domain | Explicit scope conflict | Use pyModeS/dump1090 as given; measure detection latency (time-to-detect), not decoder latency |
| Accounts, database persistence, cloud deployment, push notifications | Feels like a "real product" | Not needed for the Core Value; costs weeks | Flat-file recordings + in-memory state; local alert panel only |
| Real-time ML retraining / online learning | Adaptive | Unreproducible evaluation, hard to explain | Fixed detector parameters fit offline from benign recordings |
| Full-world / multi-site coverage | Scale | Single receiver sees only local airspace | Local-area focus |

## Feature Dependencies

```
Fake TCP feed server ──requires──> Recorded data (aircraft.json snapshots and/or raw Beast capture)
    └──enables──> TCP -> relay -> WebSocket pipeline
                      └──enables──> Live scoring on globe

Spoof injector ──requires──> Benign recording (timestamped)
    └──produces──> Spoofed recording + ground-truth labels
          ├──feeds──> Fake feed server (replay spoofed suite live)
          └──feeds──> Evaluation harness (needs labels + detector output)

Detectors (Kalman, dup-ICAO, RSSI, CPR, NIC/NACp) ──requires──> Normalized per-aircraft track state from the relay
    └──emit reasons──> Trust score fusion
          ├──> Trust-colored globe
          ├──> Alerts panel (with reasons)
          └──> Evaluation harness metrics

CPR detector ──requires──> Raw frames (Beast 30005 or raw 30002), NOT SBS 30003 or aircraft.json
RSSI detector ──requires──> Feed carrying signal level (aircraft.json `rssi`; Beast signal byte; NOT SBS 30003)
NIC/NACp detector ──requires──> Decoded integrity fields (aircraft.json, or Beast frames decoded with pyModeS; NOT SBS 30003)

Replay mode ──requires──> Recorded timestamped session + deterministic scoring
    └──enhanced by──> Ground-truth overlay, trust timeline

Difficulty sweep / time-to-detect / ROC ──requires──> Parameterized injector + per-message labels
```

### Dependency Notes

- **Detectors depend on feed protocol choice.** SBS 30003 has decoded lat/lon/alt/speed/callsign but no RSSI, no NIC/NACp, no raw CPR frames. Beast (30005) carries raw Mode S frames plus a signal-level byte and MLAT timestamp, so it supports CPR, RSSI and NIC/NACp (decode with pyModeS). aircraft.json has rssi, nic, nac_p, sil but no CPR. The professor's protocol is unknown, so: build Kalman + duplicate-ICAO against any feed; treat CPR/RSSI/NIC as "needs Beast or aircraft.json" and make detectors degrade gracefully (report "not evaluable" instead of silently passing). This is a roadmap-shaping risk (see Gaps).
- **Existing `test.txt` data supports only some detectors.** It is aircraft.json snapshots (has hex, rssi, alt_baro, nac_p, nic_baro, sil), so Kalman, duplicate-ICAO, RSSI and NIC/NACp can be built now; CPR needs a raw recording the team must obtain or synthesize.
- **Labels require injector-first design.** Evaluation, time-to-detect, and sweeps all depend on per-message labels existing from day one; retrofitting labels is expensive.
- **Trust fusion requires reasons from detectors.** Define a common detector output contract (score contribution + reason + evidence) before writing individual detectors.
- **Ground-truth overlay conflicts with a live-mode honest demo.** Gate it to replay/eval mode so live view does not leak labels.
- **Replay requires deterministic scoring.** Do not use wall-clock time in detectors; use message timestamps.

## MVP Definition

### Launch With (v1)

- [ ] Fake TCP feed + relay + WebSocket to existing globe — everything else depends on a live pipeline
- [ ] Injector with ghost, altered path (parameterized offset), replay, duplicate ICAO, and per-message + per-aircraft labels, seeded — defines the labeled suite
- [ ] Detector contract (score, reason, evidence) and Kalman plausibility + duplicate-ICAO detectors (work on any feed)
- [ ] Trust fusion (transparent weighted/min) with reasons, trust-colored globe, alerts panel with reasons
- [ ] Evaluation harness: per-attack-type detection rate and FPR at one threshold, benign-baseline FPR
- [ ] Replay/scrub of a session

### Add After Validation (v1.x)

- [ ] RSSI-vs-distance detector — once the benign RSSI envelope is fit and the injector models attacker RSSI honestly
- [ ] NIC/NACp/SIL sanity detector — cheap; add when fusion contract is stable
- [ ] CPR consistency detector — once raw Beast recordings exist (or an injector that emits CPR-encoded frames)
- [ ] Difficulty sweep (detection vs magnitude), time-to-detect, ROC/AUC
- [ ] Detector x attack coverage matrix in the report

### Future Consideration (v2+)

- [ ] Ground-truth overlay and trust timeline panel — polish; high demo value if time remains
- [ ] Gradual velocity-drift attack tier
- [ ] GNSS-interference regional rollup from NIC/NACp
- [ ] Barometric vs geometric altitude divergence check
- [ ] Small ML baseline (e.g. random forest on detector outputs) for comparison, not as the engine
- [ ] Multi-receiver / MLAT extension — only if more receivers become available

## Feature Prioritization Matrix

| Feature | User Value | Implementation Cost | Priority |
|---------|------------|---------------------|----------|
| Fake feed + relay + WebSocket | HIGH | MEDIUM | P1 |
| Injector (4 attack types) + labels | HIGH | MEDIUM | P1 |
| Detector output contract + reasons | HIGH | LOW | P1 |
| Kalman plausibility detector | HIGH | MEDIUM | P1 |
| Duplicate ICAO detector | HIGH | LOW-MEDIUM | P1 |
| Trust fusion + trust-colored globe | HIGH | MEDIUM | P1 |
| Alerts panel with reasons | HIGH | LOW-MEDIUM | P1 |
| Eval harness (per-type DR/FPR) | HIGH | MEDIUM | P1 |
| Replay / scrub | MEDIUM-HIGH | MEDIUM | P1 |
| RSSI vs distance detector | MEDIUM | MEDIUM | P2 |
| NIC/NACp/SIL detector | MEDIUM | LOW | P2 |
| CPR consistency detector | MEDIUM-HIGH | MEDIUM-HIGH | P2 |
| Difficulty sweep, time-to-detect, ROC | HIGH (for "proven") | MEDIUM | P2 |
| Detector x attack coverage matrix | HIGH | LOW | P2 |
| Ground-truth overlay on globe | MEDIUM | MEDIUM | P3 |
| Trust timeline per aircraft | MEDIUM | MEDIUM | P3 |
| Gradual drift attack tier | MEDIUM | LOW-MEDIUM | P3 (consider P2: cheap, honest limits) |
| GNSS-interference rollup, baro/geo altitude check | LOW-MEDIUM | MEDIUM | P3 |
| ML baseline | LOW | MEDIUM | P3 |

**Priority key:** P1 must have for launch; P2 should have, add when possible; P3 nice to have.

## Evaluation Metrics (what the literature reports; adopt these)

| Metric | Definition / Use | Literature precedent |
|--------|------------------|----------------------|
| Detection rate (recall / TPR) per attack type | Fraction of attacked aircraft (or messages) flagged. Report per type, not pooled. | JPN CPR test 99.81%; Price et al. 99.05%; Trust the Crowd >95% |
| False-positive / false-alarm rate | Flags on benign aircraft/messages. Report per aircraft-hour and per-aircraft fraction. | Design-value 5% in CPR paper; Leonardi & Sirbu "low false alarm" |
| Precision, F1, accuracy, FNR | Class-imbalance-aware summary | Ngamboe et al. 2025 (xLSTM F1 98.9%) |
| Confusion matrix | Per attack type and overall | Standard |
| ROC / AUC over trust threshold | Threshold-independent comparison | Common in ML-based work |
| Time-to-detect (detection latency from attack onset) | Seconds from first spoofed message to alert | Strohmeier IDS "within 40 s"; Ngamboe reports inference delay instead |
| Detection vs spoof magnitude | Detection rate as offset/drift grows | TU Delft MLAT works (0.75-2 km thresholds) |
| Granularity statement | Per-message vs per-aircraft vs per-track labeling | Papers differ; state which, or numbers are not comparable |

Caveat: no standard ADS-B spoofing benchmark with a fixed train/test protocol exists, so numbers across papers are not directly comparable. Closest public dataset: the Mendeley "ADS-B Message Injection Attacks Dataset" (22,316 messages; OpenSky authentic data; labels 0 = benign, 1 = path modification, 2 = ghost injection, 3 = velocity drift; 17 features incl. RSS and Doppler). Useful as a labeling-scheme template and possibly a sanity cross-check, not as a replacement for the team's own suite.

## Competitor Feature Analysis

| Feature | Fly Catcher (ANG13T) | gpswise.aero / rfi.stanford.edu | Trust the Crowd (NDSS 2021) | Our Approach |
|---------|----------------------|---------------------------------|-----------------------------|--------------|
| Detection method | Neural network classifier on logged messages | Large position-jump flags from ADS-B | Crowd-sensor trust evaluation | Transparent multi-signal fusion |
| Explainability | None documented | Map of affected areas | Statistical | Per-aircraft reasons |
| Labeled evaluation | No reported accuracy or labeling method | N/A | Yes (>95% detection for moderate deviations, 3+ sensors) | Per-type detection and FPR on our own labeled suite |
| Visualization | 3.5" radar TFT, Folium notebook map | 2D maps | N/A | Live 3D Cesium globe, trust colors, alerts, replay |
| Receivers needed | 1 | Many (aggregated) | 3+ | 1 |

## Sources

- Attack taxonomy and threat catalogue (ghost injection, flooding, trajectory modification, disappearance): survey results on arXiv 1307.3664 (Scribd copy found) and arXiv 1904.09969 "Detecting ADS-B Spoofing Attacks using Deep Neural Networks" (describes ghost injection and replay) — MEDIUM
- Price et al. / Ould Slimane et al., ADS-B Message Injection Attacks Dataset (Mendeley, https://data.mendeley.com/datasets/6fhw732ccz) — MEDIUM (via search snippet)
- Ngamboe et al., "New Machine Learning Approaches for Intrusion Detection in ADS-B", https://arxiv.org/abs/2510.08333 — MEDIUM-HIGH (fetched; gradual attacks, labels, metrics)
- Leonardi & Sirbu, ADS-B Crowd-Sensor Network and Two-Step Kalman Filter, Sensors 2021, https://pmc.ncbi.nlm.nih.gov/articles/PMC8347918 — MEDIUM
- Baege et al., timing-based anomaly detection on OpenSky, OpenSky Symposium 2023, https://journals.open.tudelft.nl/joas/article/download/7205/5909/27353 — MEDIUM
- TU Delft MLAT/particle-filter ADS-B validation theses, https://journals.open.tudelft.nl/joas/article/download/7504/6057/28325 — MEDIUM (figures partly garbled in extraction)
- Strohmeier, Lenders, Martinovic, "Lightweight Location Verification in Air Traffic Surveillance Networks" and physical-layer single-receiver IDS (Oxford ORA, https://ora.ox.ac.uk/objects/uuid:0b79de74-7fb3-442e-aabe-67b1c936a521/files/rxd07gt415) — MEDIUM
- Jansen et al., "Trust the Crowd", NDSS 2021, https://www.ndss-symposium.org/wp-content/uploads/2021-552-paper.pdf and kai-jansen/ADSB-Trust-Evaluation — MEDIUM (PDF not readable by fetch; details from search summary)
- ICAO APAC JPN working papers on CPR reasonableness test (WP11_JPN-AI.10, IP14_JPN-A.I.7.2), https://www.icao.int/sites/default/files/APAC/Meetings/2022/2022%20SURICG-7/3-Working%20Papers/WP11_JPN-AI.10-Positive-Effect-of-CPR-Reasonableness-Test-on-ADS-B-Security.pdf — MEDIUM
- Stanford GPS Lab, Lo et al., "Observations of Spoofing", ION ITM 2026, https://web.stanford.edu/group/scpnt/gpslab/pubs/papers/Lo_ION_ITM_2026_Observations_of_Spoofing.pdf; Aireon GNSS spoofing white paper (Apr 2026) — MEDIUM (excerpts only)
- Fly Catcher, https://github.com/ANG13T/fly-catcher — HIGH for what it states, which omits accuracy
- MAVPro (WiSec 2020) single-receiver verification; GhostBuster (Keizer et al., CCNC 2024) RSSI-based Remote ID analogue — LOW-MEDIUM (RSSI evidence only by analogy)

## Gaps to Address

- **Feed protocol dictates detector availability.** The SBS/Beast/aircraft.json question is unresolved (professor's output unknown). Needs an early decision or a feed-agnostic normalized track schema with per-field availability flags. Phase-level research flag.
- **Raw recording for CPR.** The team has no raw Mode S recording yet; CPR detector may need synthesized CPR-encoded injection (and then proves little) or a real Beast capture. Verify with pyModeS docs when planning that phase.
- **RSSI-vs-distance evidence is thin.** No paper isolates a pure RSSI-vs-distance test; treat expected performance as unknown and low-confidence, and verify empirically on recorded data (check that `rssi` correlates with range in test.txt before committing).
- **Honest attacker model for injected RSSI/CPR.** Needs a design decision in the injector phase to avoid circular evaluation.
- **Fusion weights/thresholds.** Literature gives no standard for combining heterogeneous detector outputs into a trust score; expect to tune on benign data and report sensitivity.
- Primary papers were not read in full (NDSS PDF unreadable via fetch); numbers quoted are from search summaries and should be re-checked before citing in the final report.

---
*Feature research for: ADS-B spoofing detection and trust visualization*
*Researched: 2026-12-10*
