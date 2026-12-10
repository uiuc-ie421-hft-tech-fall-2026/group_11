# Pitfalls Research

> Note (2026-12-10): the `legacy/` folder referenced below is now `group_10_project-main/`.

**Domain:** ADS-B spoofing-detection TESTING FRAMEWORK (spoof injector + labeled suite + pluggable detectors under test + live trust visualization on Cesium)
**Researched:** 2026-12-10
**Confidence:** MEDIUM overall. dump1090 behavior, Beast/SBS framing, CPR rules and the legacy data profile were read from primary sources or measured directly (HIGH). Detector-tuning advice (Kalman, RSSI) and evaluation-methodology advice come from domain knowledge plus thin literature (MEDIUM/LOW, tagged inline). Verify the items tagged LOW before designing around them.

**Framing:** the product is a framework for testing detection algorithms. Injection exists only to make labeled data. Detectors are replaceable. So the pitfalls that matter most are the ones that make the framework's *measurements* wrong (leakage, circularity, non-reproducibility), not only the ones that make a detector wrong.

**Phase names used below** are suggestions. Rename to match the real roadmap.

| Tag | Suggested phase |
|-----|-----------------|
| P-FEED | Feed and canonical event model (fake TCP feed, relay, recording format, timebase) |
| P-INJECT | Spoof injector, ground-truth labels, scenario manifest |
| P-API | Detector plugin contract and evaluation harness |
| P-DET | Detectors (Kalman, RSSI, CPR, duplicate ICAO, NIC/NACp) |
| P-VIZ | Trust visualization (globe colors, alerts panel) |
| P-REPLAY | Replay and scrubbing |

---

## What the legacy data actually is (measured, HIGH confidence)

Measured on `legacy/cesium_app/src/test.txt`. Several pitfalls below follow directly from this.

| Fact | Value | Consequence |
|------|-------|-------------|
| Records | 1627 JSON lines, 204 unique `hex`, 8 records per aircraft (messages counter monotonic) | It is ~8 snapshots of one aircraft.json, roughly 10-15 s of traffic. Not a session. |
| `now` field | present in 0 records (stripped by the dummy server and/or the recorder) | No absolute time axis. Position time cannot be computed (`now - seen_pos`). |
| Records with lat/lon | 741 of 1627, only 93 aircraft ever have a position | Most aircraft are position-less. Position detectors have a tiny sample. |
| Stale data | `seen` up to 298 s, `seen_pos` up to 65 s; e.g. `ad5a7f` has the identical lat/lon in all 8 snapshots while `seen_pos` climbs 3 s to 11 s at gs 86 kt | Repeated positions are not new measurements. |
| Jump | `a3a0ca` moves 7.6 km between consecutive snapshots at 383 kt | Either stale-then-fresh position or a decoder glitch. A naive detector calls it a spoof. |
| `version` | 1334 records v2, 241 v0, 52 absent | v0 aircraft are a large share (~15%) and their integrity fields are inferred, not transmitted. |
| `rssi` | -36.1 to -7.0 dBFS; median spread within one aircraft across snapshots 0.1 dB | It is a smoothed average, not per-message. |
| `alt_baro` | sometimes the string `"ground"` (e.g. `ac4cd4`) | Type error in any numeric pipeline. |
| Non-standard fields | `dlat`, `dlon`, `ELU` appear but are not in dump1090-fa `README-json.md` | Added by some legacy component (origin unknown). Do not feed them to detectors. |
| `mlat` / `tisb` | empty in every record | No TIS-B / MLAT / ADS-R traffic in the sample, so duplicate-ICAO and source-mixing logic is untested by it. |
| Area | positions span lat 39.8-42.2, lon -90.0 to -86.9 (Chicago area, aircraft near ORD) | Receiver location is not recorded anywhere. |

The legacy dummy server also replays 20 records per 750 ms tick and loops the file forever. Each aircraft's successive snapshots land ~10 ticks (~7.6 s) apart in the replay but were ~1-2 s apart in reality. It loops with no reset signal.

---

## Critical Pitfalls

### Pitfall 1: Circular evaluation (the injector grades its own homework)

**What goes wrong:**
The suite reports 95% detection, but the number only measures how well the detector matches the injector author's assumptions. This is worst for RSSI: the injector has no RF, so spoofed `rssi` is *invented*. If the injector draws spoofed RSSI from "a constant weak value" and the detector flags "RSSI uncorrelated with distance", detection is 100% by construction. The same applies to jump size vs Kalman gate, claimed NIC vs the NIC rule, and so on.

**Why it happens:**
The same team writes both sides, tunes the injector until detectors "work", and the harness has no notion of attacker strength.

**How to avoid:**
- Write an explicit attacker-capability tier for every spoof type and record it in the label: T0 naive (random fields), T1 kinematically consistent (smooth path, velocity matches position derivative), T2 field-consistent (NIC/NACp/version/category/callsign drawn from the real distribution), T3 physically aware (RSSI drawn from the real RSSI-vs-distance fit for the claimed position). Report detection per (spoof type, tier). Expect RSSI and Kalman to collapse at T2/T3; that is a finding, not a bug.
- Sweep magnitude (jump meters, drift rate, ghost speed) and report a curve, not one point.
- Mark cells "undetectable by this detector's inputs" (e.g. replay of a real track vs Kalman) so a 100% in a neighbouring cell is not read as coverage.
- Have a different person write at least one injector scenario without seeing detector thresholds.
- Literature note (LOW confidence, search-result summary only): a Kalman comparison reported detection dropping sharply when attacks closely mimic authentic ADS-B data, and a testing paper argues synthetic test sets can overstate robustness.

**Warning signs:**
Any detector at ~100% on every spoof type. Injector parameters edited right after a detector run. No tier column in results.

**Phase to address:** P-INJECT (tiers and labels), P-API (report format shows tier).

---

### Pitfall 2: Label leakage through injector artifacts

**What goes wrong:**
Injected traffic is distinguishable from real traffic by something other than the spoofing behavior, so a detector (or just a threshold) can "win" on the artifact. Concrete tells for this project:
- `hex` drawn uniformly from 24 bits. Real addresses cluster in allocated blocks (legacy data is almost all US `a…`). Ghosts with random prefixes are trivially flagged.
- Callsign formatting. dump1090 pads callsigns to 8 chars (`"RPA3455 "`); an injector that omits the padding, or uses `SPOOF01`-style names, leaks.
- Field presence and key sets. Real records show characteristic missing-field patterns (position-less records, `nic` only with a position). Injected records that are always complete leak.
- Perfect numbers. Real positions are quantized by the 17-bit CPR grid (~5 m) and carry GPS noise; injected great-circle paths with constant gs, zero altitude noise, exact `track`, and exactly 1.000 s cadence leak. Real `seen`/`seen_pos`/`messages` counters have jitter and monotonic structure.
- Onset. A ghost that appears fully formed at t0 with a large `messages` count, or a modified track that is "spoofed" from the first record, leaks.
- Ordering and placement. Injected records appended at the end of a file, sorted by hex, or sharing a source tag.
- Label channels in the data path. A `spoofed`/`label`/`source:"injector"` field, or ground truth in the same JSON line, reachable by the detector.

**Why it happens:**
Injector authors optimize for "looks plausible to me", and the data is JSON they fully control.

**How to avoid:**
- Build ghosts by transplanting statistics from real aircraft in the recording (hex from a plausible pool, callsign format, field presence pattern, version/NIC/NACp mix, RSSI vs distance scatter).
- Build duplicate-ICAO and replay spoofs by cloning *real* aircraft from the same recording.
- Put labels in a separate sidecar (`labels.jsonl` keyed by `(t, hex, seq)` plus per-aircraft onset time). The detector's input type must not have a field for them.
- Label per message with onset time. For altered paths of real aircraft, only post-onset messages are positive, so a detector is not credited for flagging an aircraft before it was altered.
- Run a **leakage probe** in the harness: train a trivial classifier (e.g. gradient-boosted trees on raw field presence, hex prefix, counter jitter, inter-arrival variance) to separate injected from real messages. If AUROC is well above 0.5 on features that are not the intended signal, the suite is leaky. Treat it as a failing test.

**Warning signs:**
A detector with no physics scores well. Feature importance dominated by hex, callsign or field-presence. Detection rate drops when the injector's RNG seed changes.

**Phase to address:** P-INJECT (generation, sidecar labels), P-API (leakage probe as a harness test).

---

### Pitfall 3: Labels or ground truth visible to the detector, or shared mutable state across plugins

**What goes wrong:**
Plugin API passes the harness's event object (which carries scenario id, label, or injected flag) straight to detectors. Or detectors share a global (e.g. one Kalman track store) so one plugin's state changes another's score, and results depend on which plugins were loaded.

**Why it happens:**
The first plugin is written inline in the harness; the "interface" is whatever the harness happened to have lying around.

**How to avoid:**
Define a canonical, label-free `Event` (see Pitfall 4/5) and give each detector its own state, constructed fresh per run (`Detector.reset()`); the harness joins labels to outputs *after* the run, keyed by `(t, hex, seq)`. Test: running detector A alone and with detector B yields identical output for A.

**Warning signs:**
Detector code imports from the injector or reads a scenario file. Results change with plugin load order.

**Phase to address:** P-API.

---

### Pitfall 4: Plugin API churn

**What goes wrong:**
The detector contract keeps changing (input shape, output shape, what "reasons" are, when `process` is called, what state a detector may keep), and every change breaks every detector, the harness, and the visualization. Typical churn triggers for this project: discovering mid-project that Kalman needs per-field ages, CPR needs raw frames, RSSI needs receiver location, or SBS carries no NIC.

**Why it happens:**
The contract is designed before the real inputs are understood, and decoded-vs-raw is not modeled.

**How to avoid:**
Decide the contract *after* the feed/event model (P-FEED) is real, then freeze and version it:
- Input: versioned canonical events with explicit units and *typed optionals*, never `None`-means-zero. Fields: `t_data` (best estimate of the true observation time), `t_recv`, `source` (`beast|sbs|aircraft_json|injected_sim`), `hex`, optional `raw_frame`, optional `pos`, `gs`, `track`, `alt_baro_ft`, `rssi_dbfs`, `nic`, `nac_p`, `version`, `addr_type`, `ages` per field.
- Capability declaration per plugin (`requires = {raw_frames, rssi, receiver_location, integrity_fields}`). The harness reports a detector as **not evaluable** on a feed that lacks a capability, never as a score of 0 or "trusted".
- Output: `Evidence(code, severity, weight, details)` with a closed enum of **reason codes** (`KINEMATIC_JUMP`, `CPR_PAIR_INCONSISTENT`, ...). Free-text reasons are rendered from codes in the UI layer. This also makes "each score exposes reasons" testable.
- Semver the contract; keep an adapter layer so Beast, SBS and aircraft.json all become the same canonical event.
- One language for scoring. The injector is Python and the legacy relay/globe are Node. Do not implement detectors twice. Score in Python, publish scores over the relay.

**Warning signs:**
More than one "small" signature change in the first detector phase. Detector code with `if feed == "sbs"` branches.

**Phase to address:** P-API (define and freeze), P-FEED (provides the canonical event).

---

### Pitfall 5: The feed protocol decides which detectors can exist (capability mismatch)

**What goes wrong:**
Detectors are designed against `aircraft.json` fields, then the professor's feed turns out to be SBS (30003) where several inputs do not exist. From the dump1090-fa source (`net_io.c`, HIGH):
- **SBS 30003** carries MSG 1-8 only: callsign, altitude, gs, track, lat/lon (only when CPR-decoded), vertical rate, squawk, alert/emergency/SPI, on-ground. **No RSSI, no NIC, no NACp, no raw frame, no version.** It also drops MLAT-sourced and non-ICAO (TIS-B) messages, unreliable aircraft and messages with >=2 corrected bits.
- **Beast 30005** has raw frames (so CPR checks, NIC/NACp, version and duplicate-ICAO evidence are all recoverable by your own decode) plus a 6-byte timestamp and a 1-byte signal level.
- **aircraft.json** (HTTP, not a TCP port) has decoded integrity fields and averaged RSSI but no raw frames and no per-message timing.
- The professor said "TCP/UDP, exact host/port/protocol unknown".

**Why it happens:**
The only recording available is decoded aircraft.json, so it silently becomes the design baseline.

**How to avoid:**
- Treat **Beast as the target** and ask the professor early: which port, which dump1090 variant (dump1090-fa, readsb, dump1090-mutability), is `--lat/--lon` set, is `--net-verbatim`/any filter applied, and can they capture a few minutes of raw Beast to a file.
- Build the canonical event model with capability flags (Pitfall 4). Keep an SBS adapter working, but declare RSSI/CPR/NIC/NACp detectors "not evaluable" on SBS.
- Make a raw Beast capture the top-priority data task. The existing test.txt cannot support CPR, Kalman tuning or any time-based evaluation (see the measured table above).

**Warning signs:**
A detector reads `data["nac_p"]` from an event that came from SBS. The fake feed server emits only JSON.

**Phase to address:** P-FEED (ask and capture early), P-API (capabilities).

---

### Pitfall 6: CPR checks attempted on decoded lat/lon, and CPR implemented wrong

**What goes wrong:**
(a) A "CPR consistency" detector is built on dump1090's already-decoded lat/lon, which is the *output* of CPR, so there is nothing to check. (b) A home-made decoder is wrong in the classic ways.

Facts (mode-s.org and dump1090-fa `track.c`, HIGH):
- Global decode needs one even and one odd frame of the same aircraft close in time. dump1090-fa uses a 10 s window airborne (25-50 s on surface). Frames from different aircraft or different times produce garbage.
- If the even and odd latitudes fall in different longitude-zone counts (NL differs, near a zone boundary), global decode must be abandoned and a new pair awaited. Treating that as an anomaly produces false alarms for every aircraft crossing a boundary.
- Local decode needs a reference within 180 NM (receiver location or last position). Without receiver location, only global decode works.
- The format is 17 bits per coordinate. The algorithm "does not guarantee the correct decoding of all positions"; wrong fixes need plausibility checks.
- dump1090 already runs these checks, a speed check and range checks. On a global-decode failure it discards both frames and bumps `cpr_global_bad`. A spoof that fails CPR never reaches aircraft.json or SBS.

**Why it happens:**
CPR is treated as "another consistency number" instead of an encoding with failure modes.

**How to avoid:**
- Run CPR checks only on raw frames (Beast). Use a vetted decoder (e.g. `pyModeS`) for reference decoding, and do not hand-roll NL(lat); test against known vectors (the mode-s.org worked example and frames near NL transitions at 10.47, 14.83, 18.19 deg lat, etc.).
- Define "CPR inconsistency" precisely: global decode from a fresh same-zone pair disagrees with local decode relative to the previous accepted position or the receiver reference beyond tolerance; or an even/odd pair spans an implausible time or distance. Exclude NL-boundary mismatches (skip, do not alarm).
- Be explicit about what CPR can catch: **naive spoofers** that inject lat/lon without correct even/odd structure, mixing frames from two sources, and replays with stale parity. A competent attacker produces valid CPR; do not claim more.
- **The injector must emit valid raw frames** for the CPR layer: DF17, correct 24-bit CRC, correct type codes, correct CPR encode of the target lat/lon for both parities, valid NIC type code. A frame with bad CRC is dropped by the real receiver and is a leak (Pitfall 2). Reference-validate by round-tripping each injected frame through the same decoder.
- **Two injection layers, labeled separately:** message layer (raw Beast frames, where CPR/duplicate checks apply) and track layer (aircraft.json/SBS-level records). A track-layer jump never occurs on a real receiver because dump1090's speed check would reject it. Label which layers each spoof is valid on.

**Warning signs:**
CPR detector fires on 100% of aircraft near a zone boundary. CPR detector "works" on aircraft.json input. Injected frames fail CRC in `pyModeS`.

**Phase to address:** P-FEED (raw capture and Beast parser), P-INJECT (valid raw frames), P-DET (CPR detector).

---

### Pitfall 7: Receiver-side filtering hides the attacks you are trying to test

**What goes wrong:**
dump1090 is not a transparent pipe. It requires an aircraft to be "reliable" (several messages) before reporting it, merges messages by ICAO into one track, rejects positions failing speed/range checks (allowance is generous, about 4/3 of max(known speed, 200 kt airborne) plus a 500 m base), and in SBS drops MLAT/TIS-B/unreliable. The injected-at-JSON suite therefore contains attacks a real deployment would never show the detector (a 100 km jump), and omits what a real attacker would send (plausible slow drift that passes the speed check).

**Why it happens:**
The injector mutates decoded recordings, which skips the receiver stage.

**How to avoid:**
- State in the scenario manifest whether each scenario is "pre-receiver" (raw frames, filtered by a dump1090 model) or "post-receiver" (already decoded). Prefer raw for realism where possible.
- Include **drift / slow-walk** spoofs that stay under dump1090's speed gate, since those are what will reach the detectors in the field.
- Document the receiver filters as part of the threat model.

**Warning signs:**
Every suite attack is a big discontinuity.

**Phase to address:** P-INJECT.

---

### Pitfall 8: Timestamp and clock handling in feeds and replay

**What goes wrong:**
There are four unrelated clocks and they get mixed:
1. aircraft.json `now` (epoch, receiver host clock), with `seen` / `seen_pos` as ages relative to `now`. The legacy dummy server dropped `now`, so absolute data time is lost.
2. Beast 6-byte timestamp: a free-running receiver counter, not wall time. It wraps, resets when dump1090 restarts, and the tick rate depends on the demodulator (clock rate not confirmed from sources I could fetch; the Jetvision doc gives 15 ns ticks for its own error field; do not assume 12 MHz without checking the receiver).
3. SBS date/time fields: written with `localtime_r`, **local timezone, no offset marker**, so DST and server-vs-laptop timezone differences produce hour-offset errors.
4. Relay receive time, which includes TCP buffering, network jitter and (if UDP) loss and reordering.

Typical failures: Kalman `dt` computed from receive time, so a burst of buffered frames gives `dt ~ 0` and infinite apparent velocity; replay stamps samples with "now", so scrubbing and speed changes break (the legacy globe does exactly this with `Cesium.JulianDate.now()`); the looped replay wraps and every aircraft "teleports back" and triggers jump alarms; the replay's real-time pacing differs from recorded pacing (the legacy server's 7.6 s vs ~1.5 s per snapshot gives ~5x apparent speeds).

**How to avoid:**
- Carry both `t_recv` and a best-effort `t_data` on every event. Define `t_data` per source: `now - seen_pos` for positions; Beast timestamp mapped through an anchor to wall time; SBS parsed with an explicit configured timezone.
- Detectors use `t_data` only and must tolerate `dt <= 0` (drop or reorder, never divide).
- Record sessions in a self-describing format (raw bytes plus `t_recv` and source metadata), not only decoded JSON.
- Replay clock is injected, deterministic, and supports speed factor. The loop emits an explicit `SESSION_RESET` event that clears detector state.
- Never run the harness against wall-clock sleeps (Pitfall 12).

**Warning signs:**
Implied speeds of several thousand knots right after reconnect. Alert storms at the replay loop boundary. Aircraft positions differ between live and replay of the same data.

**Phase to address:** P-FEED (timebase, recording format), P-REPLAY (clock-driven replay), P-API (dt guard in contract).

---

### Pitfall 9: RSSI units, meaning and receiver dependence

**What goes wrong:**
- Units differ by source. aircraft.json `rssi` is a *recent average* signal power in dBFS, always negative (dump1090-fa keeps a ring buffer of the last 8 message levels). Beast carries a byte equal to `round(sqrt(power) * 255)`, so the conversion is `dBFS = 20*log10(byte/255)` (not 10*log10; a 2x error is easy). SBS has no RSSI at all. Per-message RSSI exists only in Beast.
- dBFS depends on SDR gain/AGC and antenna chain, so a threshold tuned on the legacy Pi's recording is invalid on the professor's receiver. The legacy data spans -36 to -7 dBFS.
- Aircraft-side variation is large: antenna pattern (top vs bottom antennas), transmit power class, line-of-sight/horizon limits, multipath. A single-receiver RSSI-vs-distance rule is weak evidence; free-space predicts 20*log10(d) slope, but scatter of roughly 10 dB is normal (MEDIUM, domain knowledge). Literature on single-receiver physical-layer detection exists but relies on richer physical features, not averaged dBFS (LOW).
- Near the receiver, power saturates (legacy max is -7 dBFS).
- The smoothed value changes slowly, so it cannot show per-message transmitter changes.

**How to avoid:**
- Fit an online, per-receiver baseline (robust regression of `rssi` vs `20*log10(slant range)`, binned by distance) and score the *residual*. Do not hard-code thresholds. Require a minimum number of samples before the detector is "ready", else report not evaluable.
- Make RSSI a low-weight corroborating signal, never a stand-alone alarm. Use it mainly for "far claimed position but strong signal" and "same hex with two distinct signal-level clusters" (duplicate ICAO).
- Persist the receiver identity and gain in recording metadata. Refuse to apply a baseline fitted on a different receiver.
- Be explicit in the injector that RSSI is synthetic (Pitfall 1).

**Warning signs:**
A fixed dBFS cutoff in the code. RSSI alarms on every aircraft after switching to the professor's feed. Conversion with 10*log10.

**Phase to address:** P-DET (baseline-fit design), P-INJECT (synthetic RSSI model, tiers).

---

### Pitfall 10: Receiver location missing or wrong

**What goes wrong:**
RSSI-vs-distance needs the receiver position, but it is not in test.txt, not in SBS/Beast, and may not have been configured in dump1090 (`--lat/--lon`, which also controls local CPR decode and `maxRange`). Hard-coding a guess (e.g. "somewhere near Chicago", which is all the legacy data suggests) silently biases every distance. Using Euclidean distance on lat/lon degrees, or ignoring altitude, adds more error.

**How to avoid:**
- Ask the professor for the surveyed antenna location and whether `receiver.json` exists (dump1090-fa publishes lat/lon there when configured; MEDIUM).
- Make location explicit configuration in a session metadata file. If absent, the RSSI detector reports "not evaluable"; optionally an estimator may fit location by maximizing RSSI-vs-log-distance correlation, flagged `estimated`.
- Compute slant range from geodetic to ECEF/ENU with altitude; do not use degree arithmetic.

**Warning signs:**
A `RECEIVER_LAT = ...` constant. Distance computed with `sqrt(dlat**2 + dlon**2)`.

**Phase to address:** P-FEED (session metadata), P-DET.

---

### Pitfall 11: Kalman tuning, maneuvers, sparse updates and stale data

**What goes wrong:**
- **Stale repeats treated as measurements.** aircraft.json snapshots repeat the last position until a new message arrives (`ad5a7f` in test.txt: 8 identical positions at 86 kt). A filter updated once per snapshot sees a stopped aircraft, then a "jump" when a fresh position arrives. Update only when the position actually changed (use `seen_pos`).
- **Constant-velocity model vs turns.** A standard-rate turn (3 deg/s) at 450 kt is ~12 m/s^2 of lateral acceleration (~5 m/s^2 at 200 kt). With a CV model and small process noise, every turn and every go-around trips the gate. Use an adaptive/IMM approach or a coordinated-turn model, and size Q from the maximum plausible acceleration.
- **Sparse updates.** Gaps of 10-60 s (position-less records dominate the legacy data) make the predicted covariance large, so a gap legitimately lets a big innovation through, and a spoofer exploits it. Gate on a Mahalanobis distance with proper chi-square degrees of freedom (2 for horizontal position), not a fixed distance.
- **Measurement noise.** Constant R is wrong; derive R from `nac_p`/NIC (NACp 11/10/9/8 correspond roughly to EPU under 3 m / 10 m / 30 m / 93 m). v0 aircraft have inferred NACp (Pitfall 13).
- **Coordinates.** Filtering in raw lat/lon degrees makes the longitude metric depend on latitude. Use a local ENU frame per track.
- **Poisoning and lock-out.** Feeding a spoofed point into the filter drags the track; rejecting forever means a legitimate re-acquisition after a gap is never accepted. Keep outliers out of the update, but re-initialize after N consistent rejections and emit an explicit `TRACK_REINIT` evidence item.
- **Altitude.** `alt_baro` (25 ft or 100 ft quantization, can be the string `"ground"`) and `alt_geom` differ by hundreds of feet; vertical rate is noisy. Handle types explicitly.
- **Use claimed velocity.** Compare reported gs/track with the position-derived velocity; many ghosts violate this, and it needs no tuned Q.
- **Test data scarcity.** test.txt cannot tune a Kalman filter (about 10 s, ~93 aircraft with positions, unknown dt). Tuning needs a multi-minute capture.

**Warning signs:**
Alarms concentrate at turns, at takeoff/approach, or immediately after gaps. Alarm rate scales with snapshot rate. Filter covariance exploding on position-less aircraft.

**Phase to address:** P-DET (kinematic detector), P-FEED (provide longer captures).

---

### Pitfall 12: Non-reproducible runs

**What goes wrong:**
The same suite gives different numbers on two runs, so regressions cannot be told from noise and results cannot be cited. Sources: unseeded RNG in the injector or in detectors; evaluation driven through the live TCP/WebSocket path with async scheduling and wall-clock sleeps (the legacy timer-chunk replay); dict/set iteration order; mixed `t_recv`/`t_data`; library version drift; results not tied to the exact input.

**How to avoid:**
- Every scenario is generated from `(source_recording_sha256, injector_version, scenario_params, seed)` and written with a manifest. Same inputs give byte-identical output (test this).
- The evaluation harness reads events from a file through an in-process iterator with an injected clock, sorted by `(t_data, seq)`. The TCP path gets a small number of integration tests proving equivalence, not the full evaluation.
- Results record detector version and config hash, harness version, library versions (lockfile), and the manifest id.
- Use fixed-seed multi-run bootstrap for confidence intervals (Pitfall 15).

**Warning signs:**
Results differ between laptop and CI. A `time.sleep` in the evaluation path. Detectors using `datetime.now()` or `time.time()`.

**Phase to address:** P-INJECT (determinism and manifest), P-API (harness).

---

### Pitfall 13: NIC / NACp / version handling

**What goes wrong:**
- Integrity fields are **self-reported by the (possibly lying) transmitter**. A spoofer chooses perfect NIC/NACp, so "high NIC means trustworthy" is exactly backwards for an adversary. Low NIC from an honest old aircraft then looks suspicious (false positive).
- Version dependence. DO-260 (v0), DO-260A (v1) and DO-260B (v2) define operational-status and integrity fields differently; v0 has no operational-status message, so dump1090-fa **infers** `nic`/`rc`/`nac_p`/`sil` for v0 aircraft from the position message type code (ED-102A tables, from `track.c`). These are not transmitted values and say nothing about the aircraft's real accuracy. In test.txt v0 is 15% of records and 52 records have no `version` yet.
- NIC from a position type code needs the NIC supplement bits that arrive in separate operational-status messages, so `nic` may be missing or wrong until those arrive. Missing means *unknown*, not *low*.
- Numeric comparison of NIC across versions or treating `rc` (meters, derived by dump1090) and `nic` interchangeably.
- Detector logic like "NACp 10 but filter residual 200 m" is good only if R/EPU is mapped correctly (Pitfall 11).

**How to avoid:**
- Treat integrity fields as claims to cross-check against kinematics, not as trust inputs. Tag every integrity field with `inferred: bool` (true for v0) and `version`.
- Score "claim vs evidence" (reported EPU vs observed residual, `nac_v` vs velocity noise) and "consistency of claims over time" (version or NIC flipping for one hex), not absolute level.
- Handle "unknown" as a first-class state in canonical events and in trust scoring.
- Injector: draw `version`, `nic`, `nac_p`, `sil` jointly from the real recording's empirical distribution (Pitfall 2), including v0 aircraft.

**Warning signs:**
All v0 aircraft are flagged. Perfect-integrity ghosts get the best trust scores. `None` treated as 0.

**Phase to address:** P-DET (NIC/NACp detector), P-INJECT (joint sampling).

---

### Pitfall 14: Duplicate-ICAO false alarms and unobservable duplicates

**What goes wrong:**
- On a single receiver dump1090 merges two transmitters with one ICAO into one track, so a duplicate is **not visible as two aircraft**; it appears as a position that alternates between two loci, failed CPR pairs (even from A, odd from B), alternating callsign/squawk/altitude, and bimodal RSSI. A "same hex seen twice" check finds nothing in decoded output.
- False alarms: TIS-B / ADS-R rebroadcasts of a real aircraft (non-ICAO `~` hex in aircraft.json, DF18, `tisb` field list), MLAT-derived positions (no NIC, different noise), CRC-corrected single-bit errors that create a brief ghost address with a handful of messages (the legacy data has many records with `messages` under 30), and ICAO/registration mismatches from operators that did not reconfigure the transponder.
- Base rate: real duplicate addresses are rare (an ICAO China study found nine aircraft from five operators). So real-world evaluation will be dominated by injected duplicates and by decoder artifacts.
- SBS output removes MLAT and non-ICAO traffic, so on SBS the legitimate rebroadcast confusion is hidden but evidence is thinner too.

**How to avoid:**
- Define the detector as a *multi-evidence* rule on raw/decoded streams: simultaneous bimodality across at least two of position cluster, velocity/track conflict, callsign or squawk alternation, CPR pair inconsistency, signal-level clusters. Single evidence gives a low weight.
- Require a minimum message count and a minimum persistence before alarming. Separate `addr_type` (ICAO vs TIS-B vs ADS-R vs MLAT) so rebroadcasts are modeled, not flagged.
- Injector: clone a real aircraft from the same recording with a second trajectory at plausible range, with its own consistent CPR frames and RSSI. Mark the label `DUPLICATE_ICAO` for both streams after onset.
- Report FPR on a recording that contains TIS-B/ADS-R/MLAT traffic. test.txt contains none, so a real capture is needed.

**Warning signs:**
Zero duplicate detections on SBS input. Alerts on `~` addresses. Alerts on aircraft with fewer than ~10 messages.

**Phase to address:** P-DET (duplicate detector), P-FEED (capture with TIS-B/MLAT in it).

---

### Pitfall 15: Overfitting to the synthetic suite and statistical thinness

**What goes wrong:**
Thresholds, gains and score weights are tuned on the same suite used to report the final numbers, so the report is optimistic. With roughly 100-200 aircraft per recording and ~93 with positions, per-spoof-type rates carry very wide confidence intervals; a reported 0.95 from 20 injected aircraft is 0.75-0.99 at 95% confidence.

**How to avoid:**
- Split **by recording and by scenario seed**, not by message. Tune on a dev split; freeze the held-out split and report on it once per release.
- Regenerate fresh-seed variants of the same scenario for a robustness check.
- Report Wilson/bootstrap confidence intervals and the counts behind each rate.
- Keep a **hard-negative set**: real maneuvers, real stale data, real v0 aircraft, TIS-B/MLAT traffic, decoder glitches. Detectors are judged on these too.
- Keep the label for "real but anomalous" (a real glitch in a "clean" recording). Clean recordings are not guaranteed clean: assume label noise and triage the top false positives by hand.

**Warning signs:**
Thresholds changed after viewing the final report. One recording for everything.

**Phase to address:** P-API (split and CI support), P-INJECT (hard negatives).

---

### Pitfall 16: Wrong or misleading metrics

**What goes wrong:**
- Per-message FPR looks tiny but is unusable. At 100 aircraft and several messages per second, a 0.1% per-message FPR is alerts every few seconds. The user-visible rate is **false alarms per aircraft-hour** (or per hour of session).
- Detection rate "per spoofed aircraft" hides latency: flagged 5 minutes after onset may be useless. Report **time-to-detect** from onset.
- Spoofing is rare, so accuracy and ROC-AUC mislead. Use precision-recall and operating points at a fixed false-alarm budget.
- The "trust score" is treated as a calibrated probability; it is just a combination of heuristic evidence. Calibrate (reliability plots) or call it a score.
- Per-detector results vs fused-score results are conflated; evaluate each plugin standalone *and* the fusion.
- "Unknown / insufficient data" counted as trusted (or as a miss) without saying so. Report coverage (fraction of aircraft/time each detector was evaluable).
- Per-class macro averages hide a class at 0%.

**How to avoid:**
Fix the metric definitions early and have the harness compute: per-spoof-type detection by aircraft, time-to-detect distribution, FP per aircraft-hour on hard negatives, PR curve, coverage, all by tier. Alert logic gets hysteresis (alarm needs persistence) and the harness evaluates the *alarm*, not the raw score.

**Warning signs:**
One headline number. No time-to-detect. FPR quoted per message.

**Phase to address:** P-API (metrics), P-VIZ (alarm hysteresis).

---

## Moderate Pitfalls

### Pitfall 17: Beast and SBS parsing mistakes

**What goes wrong:**
Beast uses `0x1A` as the escape byte and any literal `0x1A` in the timestamp, signal byte or message body is **doubled**; a parser that reads fixed lengths without un-escaping desynchronizes randomly (HIGH, dump1090 source and Jetvision docs). Other issues: frame types `'1'` (Mode A/C, 2-byte), `'2'` (short, 7-byte), `'3'` (long, 14-byte) have different lengths; TCP delivers partial frames; the 48-bit timestamp wraps; SBS lines split across reads; `\r\n` vs `\n`; reconnect and backpressure.

**Prevention:**
Stream parser with a resync state machine and a fuzz test using random byte splits and recorded frames containing `0x1A`. Property-test parse/serialize round trips. The fake feed server must emit exactly the byte format real dump1090 emits (including the escape doubling and SBS CRLF), otherwise the relay is tested against an idealized feed.

**Phase to address:** P-FEED.

---

### Pitfall 18: "Fake TCP feed" fidelity

**What goes wrong:**
The fake feed replays decoded data, so it cannot exercise Beast parsing, CPR, per-message RSSI or timing. It also differs from real dump1090 in connection semantics (a real one pushes only to currently connected clients and does not replay history; reconnects lose data).

**Prevention:**
Fake feed must replay a *raw capture* (with original inter-arrival timing and a speed factor) and be switchable to SBS. Until a raw capture exists, mark all CPR/RSSI/timing features "blocked on capture", not "implemented".

**Phase to address:** P-FEED.

---

### Pitfall 19: Replay and "seek" semantics for stateful detectors

**What goes wrong:**
Scrubbing backward in a replay while detectors hold Kalman/CPR state gives results depending on scrub history. Detectors cannot be cheaply "seeked".

**Prevention:**
Pre-compute scores and evidence offline into an indexed timeline (keyed by `t_data`) and have replay display stored results; for live mode run detectors online. Seeking = lookup, not re-running state machines. Detector state snapshots at intervals if live-seek is needed.

**Phase to address:** P-REPLAY.

---

### Pitfall 20: Clean recordings are not guaranteed clean; real anomalies are labeled as negatives

**What goes wrong:**
A "clean" recording contains real decoder glitches, stale positions, MLAT/TIS-B and possibly real spoofing. A detector correctly flagging one is scored as a false positive.

**Prevention:**
Triage top FPs by hand and add a `real_anomaly` annotation in a separate label file; report FPR with and without them. Never silently relabel.

**Phase to address:** P-API.

---

### Pitfall 21: Cesium performance with many entities and per-tick updates

**What goes wrong (MEDIUM, Cesium blog/forum, plus code read):**
- The Entity API's billboard and label visualizers iterate over all graphics each update; a Cesium team test with 15,000 entities spent a third of scripting time in each (about 4.5 s and 3.2 s of ~19 s before their fix). Cesium docs say each `PointPrimitiveCollection`/`BillboardCollection` add or remove rewrites a vertex buffer, so batch adds and prefer a few large collections.
- The legacy globe creates **3 entities per aircraft** (glTF model + label + path with `resolution: 1`, an ellipsoid and a cylinder), loads the model asynchronously per aircraft from Ion, and uses `CallbackProperty(..., false)` for cone orientation that is evaluated every frame. Fine for 200 aircraft (~600 entities), poor at several hundred or when trust-color changes touch material properties each tick. The cone callback appears to reference variables (`planeData`, `key`, `rec`) that are not defined in the visible code and a `try/catch` swallows the error (verify).
- `requestRenderMode: true` with `maximumRenderTimeChange: Infinity` means sampled-property motion will not repaint unless code calls `requestRender()`.
- Async `create()` plus updates arriving before creation completes can race and duplicate entities.
- Needs an Ion token and network at runtime (terrain plus model asset).

**Prevention:**
Trust is a few discrete bands, so recolor only on **band change**. Drop the ellipsoid/cone for non-focused aircraft. Use billboards/points with a shared model only for the focused aircraft. Cache the model resource once. Cull and cap at an agreed N. Wrap batch updates in `entities.suspendEvents()/resumeEvents()`. Throttle display separately from scoring (scoring must not sit downstream of the 1 s display throttle). Test with a synthetic 1000-aircraft load before building more UI.

**Phase to address:** P-VIZ.

---

### Pitfall 22: Trust display semantics

**What goes wrong:**
Color-only encoding (fails for color-blind users); continuous gradients that flicker; "no data" aircraft shown as green; scores jitter around a threshold; alert entries vanish when the aircraft entity is removed after the 30 s stale timeout (the legacy cleanup is wall-clock based; it also fades after 10 s); reasons shown as free text that cannot be checked against evidence.

**Prevention:**
Discrete bands plus an explicit grey "insufficient data". Hysteresis (separate raise/clear thresholds, minimum dwell). Alerts stored in their own list (not tied to entity lifecycle) with reason codes, evidence detail, and onset time. Use shape or icon in addition to color.

**Phase to address:** P-VIZ.

---

### Pitfall 23: Legacy code carried forward unexamined

**What goes wrong:**
The globe reads `data.lat ?? data.dlat` and `dlon`, fields from an unknown legacy source, and uses wall-clock timestamps. The legacy `types.ts` declares `AircraftMessage.data.now` but the dummy server omits it. Fragile parsing (`alt_baro` `"ground"`).

**Prevention:**
Define one canonical message schema at the relay boundary and validate against it (e.g. JSON Schema). Reject or normalize unknown fields. Do not let the frontend decide data time.

**Phase to address:** P-FEED.

---

## Minor Pitfalls

### Pitfall 24: Scope drift into Group 9 territory
**What goes wrong:** Optimizing decode latency, benchmarking the relay, or building camera/FPGA features.
**Prevention:** Keep parsing "good enough" and tested; any latency number is only for the project's own sanity.

### Pitfall 25: Position-less aircraft
**What goes wrong:** Most legacy aircraft have no position, and detectors that require it silently skip them, showing them as trusted.
**Prevention:** Show them as "insufficient data". Count them in coverage metrics.

### Pitfall 26: Unit mix-ups
**What goes wrong:** Feet vs meters, knots vs m/s, NM vs km, degrees vs radians, magnetic vs true heading (`track` is ground track; `true_heading`/`mag_heading` are different fields in the data).
**Prevention:** Units in field names (`alt_baro_ft`, `gs_kt`) in the canonical event, one conversion module.

---

## Technical Debt Patterns

| Shortcut | Immediate Benefit | Long-term Cost | When Acceptable |
|----------|-------------------|----------------|-----------------|
| Inject spoofs at the aircraft.json level only | Fast, no raw encoding | Cannot test CPR/duplicate; unrealistic jumps (Pitfalls 6, 7) | MVP for Kalman-only scenarios, if labeled `post-receiver` |
| Free-text reasons | Quick UI | Untestable, unaggregable | Never |
| Hard-coded receiver lat/lon and RSSI cutoff | Quick demo | Wrong on the real receiver | Throwaway spike only |
| One recording for tuning and reporting | Simple | Overstated results | Never for reported numbers |
| Evaluate through the live TCP/WS path | One code path | Non-reproducible | Integration tests only |
| Detector logic duplicated in JS and Python | Quick UI hooks | Divergent scores | Never |
| Shared global track store for all detectors | Less code | Plugin coupling | Never |
| Keep the legacy dummy server as the feed | Already works | Wrong timing, no time axis, loops without reset | Until the raw-capture fake feed exists |

## Integration Gotchas

| Integration | Common Mistake | Correct Approach |
|-------------|----------------|------------------|
| dump1090 Beast (30005) | Fixed-length reads, ignoring `0x1A` doubling | Un-escape in a resyncing stream parser; fuzz it |
| dump1090 SBS (30003) | Expecting RSSI/NIC/NACp; trusting timestamps | Declare those unavailable; parse times with an explicit timezone |
| aircraft.json | Using `lat/lon` every snapshot; ignoring `seen_pos`; treating `rssi` as per-message | Update only on fresh positions; compute `t_data = now - seen_pos`; treat `rssi` as averaged |
| dump1090 filters | Assuming the stream is raw truth | Model its speed/range/reliability filtering in the threat model |
| Beast timestamp | Using as wall time | Anchor to receive time; handle wrap and restarts |
| Cesium Ion | Hard-coded token, runtime fetch per aircraft | Env-based token, cached model, offline fallback |
| `pyModeS` (or similar decoder) | Trusting without vectors | Verify with known frames near NL transitions |
| WebSocket relay | Pushing every raw event to the browser | Aggregate per aircraft at a fixed rate; send score deltas |

## Performance Traps

| Trap | Symptoms | Prevention | When It Breaks |
|------|----------|------------|----------------|
| 3 entities + model + label + path per aircraft | Low FPS, GC stalls | Bands, shared billboards, model only on focus | ~300-500 aircraft (estimate, MEDIUM) |
| Per-frame `CallbackProperty` | Constant CPU | Constant properties, update on change | Hundreds of entities |
| Recolor every tick | Material churn | Recolor on band change only | Any size |
| Re-running detectors on scrub | Seconds of lag | Precomputed timeline | Sessions over minutes |
| Per-message JSON broadcast | WS backlog, browser freeze | Rate-limited aggregated updates | Busy airspace (hundreds of aircraft, several msgs/s each) |
| Unbounded `SampledPositionProperty` history | Memory growth | Cap samples (legacy uses 300), trim | Long sessions |
| Python detector in the receive loop | Feed backpressure | Queue plus worker; drop-oldest policy | Burst traffic |

## Security Mistakes

| Mistake | Risk | Prevention |
|---------|------|------------|
| Sending injected data into the professor's/Group 9's live feed or a shared port | Spoofed data mixed with real data; trust issue; potentially confusing others' experiments | Separate ports/namespaces, "SYNTHETIC" banner in the UI, injector writes only to files or the fake feed |
| Synthetic aircraft not visibly labeled on the globe | Demos misread as real attacks | Visible synthetic marker driven by the label sidecar, not by the stream |
| Relay/WS bound to 0.0.0.0, no limits | Anyone on the network can read or flood it | Bind to localhost by default; message size limits |
| Parsing untrusted raw frames with unchecked lengths | Crash/DoS from malformed frames | Bounds-checked parser, fuzz tests |
| Ion token committed in source | Credential leak | Env/config file, `.gitignore` |
| Ground-truth sidecar served to the frontend in live demos | Spoils the "detector" demonstration | Serve labels only in evaluation/replay views |

## UX Pitfalls

| Pitfall | User Impact | Better Approach |
|---------|-------------|-----------------|
| Alert flood | Ignored alerts | Persistence plus hysteresis, group per aircraft |
| Color-only status | Inaccessible | Add icon/shape and text |
| Green for "no data" | False reassurance | Explicit grey "insufficient data" |
| Reasons not linked to evidence | Cannot judge validity | Reason code plus values (residual, window, thresholds) |
| Replay loses current alerts | Confusing | Alerts timeline bound to replay clock |

## "Looks Done But Isn't" Checklist

- [ ] **Injector:** produces valid CRC and CPR-encoded raw frames, not only JSON. Verify: round-trip through `pyModeS` and through a real dump1090 if available.
- [ ] **Labels:** per message, with onset time and attacker tier, stored in a sidecar the detector cannot see. Verify: grep detector inputs for label keys.
- [ ] **Leakage probe:** harness test fails if a trivial classifier separates injected from real above threshold.
- [ ] **Reproducibility:** two runs from the manifest give byte-identical outputs and metrics.
- [ ] **Time:** every event has `t_data` and `t_recv`; detectors tolerate `dt <= 0`; replay loop emits reset. Verify: feed duplicated and reordered events.
- [ ] **RSSI detector:** reports "not evaluable" without receiver location or a fitted baseline.
- [ ] **CPR detector:** ignores NL-boundary pair mismatch; passes known vectors near transitions.
- [ ] **Kalman:** does not update on stale repeated positions; has a re-init path; false-alarm rate checked on real turns.
- [ ] **NIC/NACp:** v0 inferred values flagged; missing is unknown.
- [ ] **Duplicate ICAO:** FPR measured on a recording with TIS-B/MLAT.
- [ ] **Metrics:** include time-to-detect, FP per aircraft-hour, coverage, confidence intervals, per tier.
- [ ] **Visualization:** discrete bands, grey for unknown, alert list survives entity removal, 500-1000 synthetic aircraft load test.
- [ ] **Plugin contract:** version number, capability declaration, reason-code enum, plugin run alone equals plugin run with others.

## Recovery Strategies

| Pitfall | Recovery Cost | Recovery Steps |
|---------|---------------|----------------|
| Leaky injector (2) | MEDIUM | Regenerate suite from transplanted real statistics; re-run all reports; discard old numbers |
| Circular evaluation (1) | MEDIUM | Add tiers, independent scenario author, magnitude sweeps; restate results |
| Plugin API churn (4) | HIGH | Introduce adapter shim and version; port detectors one by one |
| Wrong time base (8) | HIGH | Re-record sessions with both clocks; rewrite dt handling; re-tune |
| Decoded-only recordings (5, 6) | HIGH | Capture raw Beast; re-implement CPR detector and injector's raw layer |
| Overfit thresholds (15) | LOW-MEDIUM | New held-out seeds/recordings; retune on dev only |
| Non-reproducible runs (12) | MEDIUM | Add manifests and seeds; remove wall clock from the harness |
| Cesium slowdown (21) | MEDIUM | Switch to primitive collections for non-focused aircraft |
| Metric mismatch (16) | LOW | Recompute from stored per-message outputs (store them) |

## Pitfall-to-Phase Mapping

| Pitfall | Prevention Phase | Verification |
|---------|------------------|--------------|
| 1 Circular evaluation | P-INJECT / P-API | Results table has tier and magnitude axes; one scenario authored blind |
| 2 Label leakage (injector) | P-INJECT / P-API | Leakage probe AUROC near 0.5 on non-signal features |
| 3 Labels visible / shared state | P-API | Detector input type has no label field; solo equals combined output |
| 4 Plugin API churn | P-API | Frozen versioned contract; second detector added without contract change |
| 5 Protocol capability mismatch | P-FEED | Raw Beast capture exists; capability flags tested on SBS input |
| 6 CPR on decoded lat/lon / bad CPR | P-FEED, P-INJECT, P-DET | Known-vector tests; injected frames decode with the reference decoder |
| 7 Receiver filtering hidden | P-INJECT | Manifest marks pre/post-receiver; drift scenarios present |
| 8 Timestamps / replay clock | P-FEED, P-REPLAY | Loop and reconnect tests; no wall clock in harness |
| 9 RSSI units / receiver dependence | P-DET | Unit tests of byte-to-dBFS; baseline fitted per receiver |
| 10 Receiver location | P-FEED, P-DET | Detector reports not-evaluable without location |
| 11 Kalman tuning | P-DET | FP rate on real turns and gaps from a multi-minute capture |
| 12 Non-reproducible runs | P-INJECT, P-API | Byte-identical rerun from manifest |
| 13 NIC/NACp versions | P-DET, P-INJECT | v0 aircraft not penalized; joint sampling in injector |
| 14 Duplicate ICAO | P-DET, P-FEED | FPR on TIS-B/MLAT traffic; multi-evidence rule |
| 15 Overfitting / thin stats | P-API, P-INJECT | Held-out split; CIs reported |
| 16 Metrics | P-API, P-VIZ | Time-to-detect and FP/aircraft-hour in every report |
| 17 Beast/SBS parsing | P-FEED | Fuzz tests with `0x1A` bytes and split reads |
| 18 Fake feed fidelity | P-FEED | Fake feed replays raw capture with real timing |
| 19 Replay with stateful detectors | P-REPLAY | Scrub backward gives identical scores |
| 20 "Clean" data not clean | P-API | Real-anomaly annotation file |
| 21 Cesium performance | P-VIZ | 1000-aircraft load test holds target FPS |
| 22 Trust display semantics | P-VIZ | Grey state, hysteresis, alerts independent of entity lifetime |
| 23 Legacy code carried forward | P-FEED | Schema validation at relay boundary |

## Open questions that gate the above

1. Which protocol, port and dump1090 variant does the professor's receiver expose; is `--lat/--lon` set; can a few minutes of raw Beast be captured? (Pitfalls 5, 6, 8, 10)
2. Is the receiver the same hardware and gain as the legacy Pi? (Pitfall 9)
3. Beast timestamp clock rate on that receiver is unverified. (Pitfall 8)
4. Where did `dlat`, `dlon` and `ELU` in test.txt come from? (Pitfall 23)

## Sources

- dump1090-fa `README-json.md` (rssi in dBFS, seen/seen_pos, `~` hex, mlat/tisb): https://raw.githubusercontent.com/flightaware/dump1090/master/README-json.md (HIGH, read directly)
- dump1090-fa `track.c` (speed_check, CPR windows, reliability, v0 inference, 8-sample signal ring): https://raw.githubusercontent.com/flightaware/dump1090/master/track.c (HIGH, read via fetch summary)
- dump1090-fa `net_io.c` (SBS fields and filters, localtime, Beast framing and signal byte formula): https://raw.githubusercontent.com/flightaware/dump1090/master/net_io.c (HIGH, read via fetch summary; last 3.5 kB not read)
- Jetvision Mode-S Beast data output formats (escape doubling, frame layout): https://wiki.jetvision.de/wiki/Mode-S_Beast:Data_Output_Formats (HIGH for framing; clock rate not stated)
- mode-s.org airborne position / CPR: https://mode-s.org/1090mhz/content/ads-b/3-airborne-position.html (HIGH)
- Cesium Entity API performance: https://cesium.com/blog/2018/06/21/entity-api-performance/ and Cesium point performance tips https://cesium.com/blog/2016/03/02/performance-tips-for-points (MEDIUM, older posts)
- ADS-B injection datasets and Kalman/crowd-sensing literature (search-result summaries, not read in full): Ould Slimane et al. Mendeley dataset https://data.mendeley.com/datasets/6fhw732ccz ; Leonardi and Sirbu, Sensors 2021 https://www.ncbi.nlm.nih.gov/pmc/articles/PMC8347918/ ; Strohmeier et al. single-receiver physical-layer detection https://www.cs.ox.ac.uk/files/7230/cpss_strohmeier.pdf (LOW)
- Duplicate ICAO causes: ICAO APAC guideline on ICAO address and ID inconsistencies; EASA SIB 2011-14; ICAO China address quality presentation (via search, LOW-MEDIUM)
- Measured: `legacy/cesium_app/src/test.txt`, `dummy-dump1090-server.js`, `app.js` (HIGH)
- Domain knowledge, not source-verified (MEDIUM/LOW): turn-rate acceleration arithmetic, NACp to EPU table, RSSI scatter magnitude, Cesium entity thresholds.

---
*Pitfalls research for: ADS-B spoofing-detection testing framework with live trust visualization*
*Researched: 2026-12-10*
