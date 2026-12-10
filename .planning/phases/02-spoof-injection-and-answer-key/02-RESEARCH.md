# Phase 2: Spoof Injection and Answer Key - Research

**Researched:** 2026-12-10
**Domain:** ADS-B attack models from the literature, realistic synthetic traffic, labeled dataset construction, leakage testing
**Confidence:** HIGH for receiver behavior and data facts (read from source code or measured); MEDIUM for attack definitions (papers found and their claims taken from abstracts, project research and search results, not full-text reads); our own design judgment is marked as such.

## Summary

Every ADS-B spoofing study builds its test data the same way: take real traffic, inject attacks in software, and keep labels "by construction" [S1][S2][S4][S5][S9]. ADS-B has no authentication, so anyone with a transmitter can send messages that look real [S2][S3]. Phase 2 builds that machinery, with three additions the project research says are needed for the numbers to mean anything: attacker strength tiers (so we do not grade our own homework, Pitfall 1), field statistics copied from real aircraft (so fakes cannot be spotted by an artifact, Pitfall 2), and a leakage probe that proves it [S16].

The biggest data fact: our only real recording, Group 10's `test.txt` [S18], covers about 9 s. That is too short for replay, slow drift or time-to-detect, so a seeded simulator of benign traffic is part of this phase (our judgment; the same pattern is suggested in `research/STACK.md` § Stack Patterns, "synthesise baseline traffic ... mark such datasets `source: synthetic`").

**Primary recommendation:** build the traffic model (trajectory + emitter + profile) first, because ghosts, duplicate-ICAO clones and the benign simulator all use it; then the injector engine and the answer-key writer; then attacks; then suites and the leakage probe.

**In plain words:** researchers can't wait for real hackers, so they make fake attacks and keep a list of exactly what they faked. We do the same. Because we only have 9 seconds of real data, we also build a "flight simulator lite" that produces hours of normal-looking traffic to plant the fakes in.

## Phase Requirements

| ID | Description | Research support |
|----|-------------|------------------|
| SCEN-01 | Byte-identical scenarios from recording + spec + seed | §6 Determinism [S13] |
| SCEN-02 | Ghost aircraft | §2 [S1][S2][S3] |
| SCEN-03 | Altered path | §2 [S1][S2][S4] |
| SCEN-04 | Replay | §2 [S2][S9] |
| SCEN-05 | Duplicate ICAO | §2 [S2]; project PITFALLS Pitfall 14 |
| SCEN-06 | Gradual drift | §2 [S5][S4] |
| SCEN-07 | Per-message labels and per-attack intervals | §5; ARCHITECTURE Pillar 2 |
| SCEN-08 | Real field statistics; attacker RF model | §3, §4 [S8][S9][S10] |
| SCEN-09 | Named suites with dev/test, clean, hard negatives | §7 [S12][S14]; Pitfall 15 |

## Findings

### 1. What real data we have (HIGH, measured 2026-12-10 on `test.txt` [S18])

| Fact | Value | Consequence |
|------|-------|-------------|
| Length | 1627 records, 8 snapshots, ~9.1 s (Phase 1 research §1) | Too short for replay/drift/time-to-detect. Build `adsbt synth`. |
| Area | positions lat 39.84-42.16, lon -89.97 to -86.86; median 41.62, -87.99 (Chicago area) | Default synthetic receiver at the centroid, `provenance: estimated`. |
| Integrity fields (records with positions) | (version, nic, nac_p, sil): (2,8,10,3) 348, (2,9,10,3) 191, (2,8,9,3) 152, (0,8,8,2) 16, (2,10,10,3) 16, ... | Sample these jointly (T2+). Random NIC/NACp would leak (T0 is meant to). |
| RSSI | -36.1 to -7.0 dBFS, median -30.1 | Marginal distribution for hosts without a range fit. Receiver location unknown, so no RSSI-vs-range fit on `test.txt` (T3 rejected there). |
| Category | A3 552, A1 416, A2 272, none 259, C0 64, A5 32 | Draw ghost categories from this. |
| Callsigns | all 8 chars padded in raw `flight` (trimmed by the Phase 1 converter); prefixes AAL, ASA, DAL, ENY, FFT, GJS, LXJ, ... and N-numbers | Draw shapes and prefixes from the profile, never invent `SPOOF01` (Pitfall 2). |
| ICAO prefixes | `a0`-`ad` (US block), plus `71`, `c0` | Ghost addresses from the observed blocks; US addresses are in the block allocated to the United States by ICAO [S17]. |
| Altitude / speed | alt 450-43,000 ft (median 6,850); gs 0-528.7 kt (median 212) | Per-category distributions in the profile. |
| Field presence | e.g. `nic` only with a position; `version` missing on 52 records; `flight` on 760 of 1627 | Presence patterns are sampled, not "always complete". |

### 2. Attack types and where they come from (MEDIUM; sources found 2026-12-10)

- **Ghost aircraft injection.** Sending position messages for an aircraft that does not exist. Demonstrated in practice by Costin and Francillon [S3] and in a lab by Schäfer, Lenders and Martinovic [S1]; listed in the Strohmeier et al. survey [S2]; label 2 in the Mendeley injection dataset [S4]; one of the attacks in Ying et al. [S9].
- **Trajectory modification (our `path_shift`).** Changing a real aircraft's reported track, by message modification or by overshadowing/injecting with its address [S1][S2]; label 1 ("path modification") in [S4].
- **Replay.** Re-sending previously recorded legitimate messages; listed as an ADS-B attack in [S2] and considered in [S9]. Project research (FEATURES.md) notes that a same-ICAO verbatim replay is invisible to plausibility checks alone; our truth record says which replay variant was used so the report can show that honestly.
- **Duplicate ICAO (masquerade / impersonation).** Transmitting with a real aircraft's 24-bit address while it is flying, so two tracks share one identity [S2]. Real duplicates are rare (project PITFALLS Pitfall 14 cites a study that found nine aircraft from five operators), so evaluation relies on injected ones.
- **Gradual drift.** Small per-message changes that each look plausible: Ngamboe et al. [S5] use +82 ft altitude, +1.9 kt speed, +1 deg heading per message; [S4] has a "velocity drift" label (3). We also provide position drift in m/s because it passes dump1090's speed check (§4) and so is what a real receiver would forward.

Not in SCEN-01..09 (deferred): aircraft disappearance and flooding [S1][S2].

Caveat (honesty note): arXiv and Mendeley were blocked from this environment, so the attack definitions above come from abstracts, search results and the project's earlier research, not full-text reads. Plan 02-05 includes a task to read the full texts and correct `docs/attacks.md` if anything differs.

### 3. Attacker strength (tiers) and RF model (MEDIUM; design per Pitfall 1)

A single ground transmitter cannot make its signal strength match every position it claims: received power falls with distance from the **transmitter**, roughly log-distance path loss [S10]. That is the physical basis of RSSI-based location verification [S8] and of physical-layer features in [S9]. So the honest default (`attacker_site`) computes injected RSSI from the attacker's site, not the claimed position. A capable attacker who knows the receiver can shape power to fake the right RSSI (`distance_consistent`, T3); including that tier shows where RSSI checks stop working instead of hiding it (Pitfall 1, our judgment).

| Tier | Kinematics | Integrity / identity fields | RSSI |
|------|-----------|-----------------------------|------|
| T0 naive | may jump; velocity not matched | random / constant | `fixed` |
| T1 kinematic | smooth; velocity matches path | random / constant | `attacker_site` |
| T2 field-consistent | as T1 | joint draw from profile | `attacker_site` |
| T3 physically aware | as T1 | joint draw from profile | `distance_consistent` (needs known receiver) |

Path-loss model (our assumption, parameters documented in `sim/rf.py`): `rssi_dbfs = P0 - 10 n log10(d / d0) + N(0, sigma)`, clipped to [-50, 0] dBFS, with `n = 2` (free space) default [S10]; P0 and sigma fit from data when a receiver is known, else defaults chosen so the synthetic range spread matches `test.txt`'s -36 to -7 dBFS.

### 4. What a real receiver would filter (HIGH; read from source 2026-12-10)

dump1090-fa `track.c` `speed_check()` [S11]: with a previous position, it takes the known ground speed (or TAS x 4/3, or IAS x 2, or a 600 kt guess), multiplies by 4/3, floors it at 200 kt airborne (surface: clamp 20-150 kt), and accepts a new position only within `500 m + (elapsed + 1 s) x speed` (100 m base on the surface). Big `path_shift` jumps therefore never reach a detector on a real dump1090 feed; slow drift does. We do not drop such messages (post-receiver data), but compute `passes_speed_gate` per attack so Phase 3 can report both views (Pitfall 7).

### 5. Answer-key shape (HIGH for need; design from ARCHITECTURE Pillar 2)

- Per-message labels are needed for time-to-detect and for duplicate-ICAO (two streams share one ICAO) (project FEATURES.md; ARCHITECTURE Pillar 2).
- Per-attack intervals drive detection rate per type.
- Only post-onset messages of an altered real aircraft are positive (Pitfall 2), so `path_shift` and `drift` labels start at onset.
- Labels live only in a sidecar folder (Pitfall 3); keys are output obs ids.
- Benign "hard negative" events are recorded too, so false alarms can be broken down by cause.

### 6. Determinism (HIGH)

- NumPy `SeedSequence` spawns independent child streams; keying children by attack id makes attacks independent of each other's presence [S13]. Generator streams can change across NumPy versions, so the version goes in the manifest (NumPy's policy in the same docs).
- Python's `hash()` of strings is salted per process (PYTHONHASHSEED), so tiebreaks use `hashlib.blake2b` instead [S19].
- JSONL and gzip determinism is reused from Phase 1 (`recording/jsonl.py`: sorted keys, gzip `mtime=0`).

### 7. Hard negatives (MEDIUM)

Things normal aircraft do that naive detectors flag: standard-rate turns of 3 deg/s and steeper [S12], fast climbs and descents, holding patterns, go-arounds, message dropouts at the edge of coverage, two aircraft close together on parallel approaches, and NIC/NACp drops during GNSS interference, which are real and well documented from ADS-B data [S14]. Each is a benign event type in the simulator (D-50).

### 8. Leakage probe (MEDIUM; method from the leakage literature)

"Leakage" is when a model can predict the label from something that would not be available or meaningful in reality [S16]. Here: if a classifier can separate injected from real messages using artifacts (number precision, field presence, cadence, callsign style), any detector score on the suite is suspect. The probe uses gradient-boosted trees with group-wise cross-validation (groups = ICAO, so one aircraft never sits in both train and test folds) [S15]. A positive control with deliberate leaks proves the probe can see them (our judgment). Threshold 0.60 AUROC is our choice: well below what a useful detector needs, above chance noise on small folds.

## Standard Stack (additions for this phase)

| Package | Version | Use | License | Source |
|---------|---------|-----|---------|--------|
| scikit-learn | 1.10.0 | leakage probe (`HistGradientBoostingClassifier`, `GroupKFold`, `roc_auc_score`) | BSD-3-Clause | [S15]; version from `research/STACK.md` (PyPI, 2026-12-10) |
| numpy | 2.5.5 (from Phase 1) | trajectories, RNG | BSD-3-Clause | [S13] |
| pyModeS | 3.7.0 (from Phase 1) | CPR decode for position quantization (`position.airborne_position_with_ref`, `cprNL`) | GPL-3.0 | [S19b] |

scikit-learn goes in an `eval` optional dependency group plus `dev`, so the core package does not need it at runtime.

## Don't Hand-Roll

| Problem | Use |
|---------|-----|
| CPR decode, NL function | pyModeS `position.*`, `cprNL` [S19b] |
| Classifier + grouped CV + AUROC | scikit-learn [S15] |
| Independent RNG streams | `numpy.random.SeedSequence` [S13] |
| Deterministic JSONL/gzip | Phase 1 `recording/jsonl.py` |

Hand-rolled on purpose: CPR *encode* for quantization (~30 lines of the formulas in [S7]; pyModeS has no encoder, `research/STACK.md` §1), trajectory legs, emitter, attacks.

## Common Pitfalls (phase-specific)

1. Injected positions with more decimal places than CPR allows (leak). Quantize through CPR encode/decode [S7].
2. Fixed 1.000 s cadence or always-complete records (leak). Sample cadence and presence from the profile.
3. Labels inside `obs.jsonl` or a distinct `src` (leak). Sidecar only; copy host `src`.
4. Changing one attack changes the others (non-reproducible sweeps). Per-attack child seeds.
5. Large jumps only (unrealistic, Pitfall 7). Include drift; report `passes_speed_gate`.
6. Same seeds or bases in dev and test (overfitting, Pitfall 15). Builder rejects overlap.
7. Counting "clean" as truly clean (Pitfall 20). Real bases can contain real anomalies; the probe and Phase 3 triage handle it, Phase 2 never relabels.

## Sources

Checked = located on 2026-12-10 (via web search or source read). "Not full-text" = claims taken from the abstract, search snippets or project research; to be confirmed by reading (plan 02-05 Task 3).

| Key | Source | Used for | Status |
|-----|--------|----------|--------|
| S1 | M. Schäfer, V. Lenders, I. Martinovic, "Experimental Analysis of Attacks on Next Generation Air Traffic Communication," ACNS 2013, LNCS 7954, Springer. doi:10.1007/978-3-642-38980-1_16. PDF: https://disco.cs.rptu.de/downloads/publicationfiles/SLM13.pdf | ghost injection, trajectory modification, disappearance, flooding | checked, not full-text |
| S2 | M. Strohmeier, V. Lenders, I. Martinovic, "On the Security of the Automatic Dependent Surveillance-Broadcast Protocol," IEEE Communications Surveys & Tutorials 17(2), 2015. arXiv:1307.3664. https://www.cs.ox.ac.uk/publications/publication8644-abstract.html | attack taxonomy (injection, modification, replay, impersonation); lack of authentication | checked, not full-text |
| S3 | A. Costin, A. Francillon, "Ghost in the Air(Traffic): On insecurity of ADS-B protocol and practical attacks on ADS-B devices," Black Hat USA 2012. https://www.eurecom.fr/publication/3788 | practical ghost injection | checked, not full-text |
| S4 | "ADS-B Message Injection Attacks Dataset," Mendeley Data. https://data.mendeley.com/datasets/6fhw732ccz | label scheme: 0 benign, 1 path modification, 2 ghost injection, 3 velocity drift (per project FEATURES.md) | checked (listing), site blocked here |
| S5 | M. S. Ngamboe Mvogoe et al., "New Machine Learning Approaches for Intrusion Detection in ADS-B," arXiv:2510.08333, 2025. https://arxiv.org/abs/2510.08333 | gradual attack magnitudes (+82 ft, +1.9 kt, +1 deg per message) | checked; values from project FEATURES.md (fetched earlier) |
| S6 | RTCA DO-260B, *Minimum Operational Performance Standards for 1090 MHz Extended Squitter ADS-B and TIS-B*, 2009 | message types and nominal broadcast rates | paywalled; rates taken via S7 |
| S7 | J. Sun, *The 1090 Megahertz Riddle: A Guide to Decoding Mode S and ADS-B Signals*, 2nd ed., TU Delft OPEN Publishing, 2021. https://mode-s.org/decode/ ; https://books.open.tudelft.nl/home/catalog/book/11 | CPR encoding and resolution, field resolutions, message rates | checked |
| S8 | M. Strohmeier, V. Lenders, I. Martinovic, "Lightweight Location Verification in Air Traffic Surveillance Networks," ACM CPSS 2015. https://www.cs.ox.ac.uk/files/7230/cpss_strohmeier.pdf | RSSI vs distance as a location check, so the attacker RF model matters | checked, not full-text |
| S9 | X. Ying, J. Mazer, G. Bernieri, M. Conti, L. Bushnell, R. Poovendran, "Detecting ADS-B Spoofing Attacks using Deep Neural Networks," IEEE CNS 2019. doi:10.1109/CNS.2019.8802732. arXiv:1904.09969 | ghost and replay-style attacks from a single attacker location; physical-layer features | checked, not full-text |
| S10 | T. S. Rappaport, *Wireless Communications: Principles and Practice*, 2nd ed., Prentice Hall, 2002, ch. 4 (log-distance path loss) | RF model formula | standard textbook |
| S11 | FlightAware dump1090-fa, `track.c`, function `speed_check()`. https://github.com/flightaware/dump1090/blob/master/track.c | receiver position filter (`passes_speed_gate`) | read 2026-12-10 |
| S12 | SKYbrary, "Standard Rate Turn," https://skybrary.aero/articles/standard-rate-turn ; FAA *Airplane Flying Handbook* (FAA-H-8083-3C) ch. 3, https://www.faa.gov/regulations_policies/handbooks_manuals/aviation/airplane_handbook | 3 deg/s standard-rate turns for trajectories and hard negatives | checked |
| S13 | NumPy documentation, "Parallel random number generation" (`SeedSequence`, spawning) and "Random sampling: compatibility policy." https://numpy.org/doc/stable/reference/random/parallel.html | independent seeded streams; version in manifest | standard docs |
| S14 | Z. Liu, S. Lo, T. Walter, Stanford GPS Lab, ION ITM 2022 paper on GNSS interference detection from ADS-B NIC/NACp. https://web.stanford.edu/group/scpnt/gpslab/pubs/papers/Liu_ION_ITM_2022_ADSB.pdf | NIC/NACp drops are a real benign phenomenon (hard negative) | checked (exact title to confirm on read) |
| S15 | F. Pedregosa et al., "Scikit-learn: Machine Learning in Python," JMLR 12, 2011; scikit-learn docs for `HistGradientBoostingClassifier`, `GroupKFold`, `roc_auc_score`, https://scikit-learn.org/stable/ | leakage probe | standard |
| S16 | S. Kaufman, S. Rosset, C. Perlich, "Leakage in Data Mining: Formulation, Detection, and Avoidance," KDD 2011; ACM TKDD 6(4), 2012. doi:10.1145/2382577.2382579 | what leakage is and why to test for it | checked |
| S17 | ICAO, Annex 10 to the Chicago Convention, Volume III, Part I, Chapter 9 and its appendix (allocation of 24-bit aircraft addresses by state) | US address block for ghost ICAOs | standard; not re-read for this phase |
| S18 | Hesperus, UIUC Group 10 (Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan), `cesium_app/src/test.txt`, MIT License (c) 2025 Derek Warner; in this repo at `group_10_project-main/` (see `CREDITS.md`) | the only real recording; field profile | in repo |
| S19 | Python documentation, `object.__hash__` and `PYTHONHASHSEED`; `hashlib.blake2b`. https://docs.python.org/3/reference/datamodel.html#object.__hash__ | deterministic tiebreaks | standard docs |
| S20 | E. Williams, *Aviation Formulary V1.47*, https://edwilliams.org/avform147.htm | great-circle distance, bearing, destination point (`geo.py`) | widely used reference; not re-read for this phase |
| S21 | FAA, 28-Day NASR Subscription (airport reference points), https://www.faa.gov/air_traffic/flight_info/aeronav/aero_data/NASR_Subscription/ | coordinates of default airports in the simulator (KORD, KMDW, KRFD, KCMI) | standard data source; values to be copied with date |
| S22 | Fawcett, "An introduction to ROC analysis", Pattern Recognition Letters 27(8), 2006, https://doi.org/10.1016/j.patrec.2005.10.010 | AUROC as the leakage measure | standard reference (added during implementation) |
| S19b | pyModeS 3.7.0, J. Sun et al., https://github.com/junzis/pyModeS (GPL-3.0) | CPR decode, `cprNL` | from Phase 1 research |

Project research files cited above (`research/PITFALLS.md`, `FEATURES.md`, `ARCHITECTURE.md`, `STACK.md`) carry their own source lists.

---

*Phase: 02-spoof-injection-and-answer-key*
*Research completed: 2026-12-10*
