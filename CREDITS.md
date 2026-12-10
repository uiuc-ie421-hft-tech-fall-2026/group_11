# Credits and sources

Project rule (Matthew, 2026-12-10): **cite everything**, and above all credit work reused
from previous class groups. See `.planning/CONVENTIONS.md` for how to cite.

## Work from previous class groups

### Group 10, "Hesperus" (UIUC, Spring 2025)

Folder: [`group_10_project-main/`](group_10_project-main/) (kept as a read-only copy).
License: MIT, Copyright (c) 2025 Derek Warner (`group_10_project-main/LICENSE`).
Team, as listed in `group_10_project-main/README.md` and `final_report.md`:

- **Derek Warner** (project lead): Julia backend (data fetching, validation, normalization,
  streaming), uncertainty and trajectory propagation.
- **Vani Ramesh**: initial Vite frontend, Cesium aircraft display, uncertainty
  visualization, terrain model.
- **Sirihaasa Nallamothu**: Julia backend and UDP sockets, Cesium frontend (aircraft
  switching, aircraft models), final report.
- **Swetha Yegappan**: uncertainty cone, real-time statistics and toggles in the Cesium
  frontend, branch merging.

What this project reuses from Hesperus:

| What | Where it is used here |
|------|-----------------------|
| Sample data `cesium_app/src/test.txt` (aircraft.json records from their receiver) | Converted by `backend/src/adsb_trust/ingest/hesperus_json.py` into `fixtures/recordings/hesperus_testtxt/`; used by tests and by the committed mock verdict stream. |
| The Cesium/Vite globe (`cesium_app/`) | Planned base for the live view (Phase 5); it will be extended, not rewritten. |
| `test.txt` field statistics (which fields and identity combinations real aircraft send, number formatting, RSSI distribution, speeds and altitudes) | Measured by `backend/src/adsb_trust/sim/profile.py` into `fixtures/profiles/hesperus_testtxt.profile.json`; drives the traffic simulator (`docs/simulator.md`) and makes injected spoofs look like real data (`docs/attacks.md`). sources.toml S18. |
| `test.txt` as a scenario base | Attack scenarios can be built directly on `fixtures/recordings/hesperus_testtxt/` (`adsbt inject`), for example in the injector tests. |
| The WebSocket protocol of `cesium_app/src/dummy-dump1090-server.js` and `services/ws.js` (`/ws`, `topic: "aircraft"`, ping/pong) | `docs/protocol/ws-v1.md` extends it so their globe keeps working. |

### Group 9 (IE 421, same term as us)

Not reused. Listed because the project is scoped to avoid overlapping their work
(`.planning/PROJECT.md`, Constraints).

## Specifications and formats

| Source | Used for |
|--------|----------|
| FlightAware dump1090-fa, `net_io.c` (https://github.com/flightaware/dump1090) | Beast framing, `0x1A` escaping, heartbeat frame, signal byte encoding (`round(sqrt(power) * 255)`, hence `20*log10(byte/255)`), SBS (port 30003) field layout and local-time behaviour. |
| Jetvision, "Mode-S Beast: Data Output Formats" (https://wiki.jetvision.de/wiki/Mode-S_Beast:Data_Output_Formats) | Beast frame types and escape rule (cross-check). |
| dump1090-fa `README-json.md` (same repository) | Meaning of aircraft.json fields (`seen`, `seen_pos`, `rssi`, `nic`, `nac_p`, ...). |
| Junzi Sun, *The 1090 Megahertz Riddle: A Guide to Decoding Mode S and ADS-B Signals*, 2nd ed., TU Delft OPEN Publishing, 2021 (https://mode-s.org/decode/) | Mode S / ADS-B message structure and CPR position encoding. The example frames in `fixtures/captures/sample.beast` are the worked examples used in this book and the pyModeS documentation. |

## Software

| Library | License | Used for |
|---------|---------|----------|
| pyModeS 3.7.0, Junzi Sun et al. (https://github.com/junzis/pyModeS) | GPL-3.0 | Decoding Mode S frames and CPR position pairs. Because of this dependency the backend package is GPL-3.0-or-later. |
| pydantic 2.14.4 (https://docs.pydantic.dev) | MIT | Manifest model and JSON Schema generation. |
| NumPy 2.5.5 (https://numpy.org) | BSD-3-Clause | Seeded random numbers for detectors, the simulator and the injector (one stream per attack, sources.toml S13). |
| scikit-learn 1.10.0 (https://scikit-learn.org) | BSD-3-Clause | Leakage probe: gradient boosting, GroupKFold, AUROC (`eval` extra). Pedregosa et al., JMLR 12, 2011 (S15). |
| Typer 0.29.3 (https://typer.tiangolo.com) | MIT | `adsbt` command line. |
| pytest, Hypothesis, mypy, ruff, import-linter, pytest-cov, uv, hatchling | various OSS | Testing, type checking, linting, packaging. |

Versions were checked on PyPI on 2026-12-10 (`.planning/research/STACK.md`).

## Phase 2 sources (spoof injection and answer key)

The full list, with what each source is used for and how far it was checked, is the
registry `backend/src/adsb_trust/sources.toml` (keys S1-S22), mirrored in
`.planning/phases/02-spoof-injection-and-answer-key/02-RESEARCH.md`. Every attack spec in
`configs/attacks/` has a `[cite]` block naming its keys, and every attack class lists its
`CITATIONS`. The main ones:

| Source | Used for |
|--------|----------|
| Schafer, Lenders, Martinovic, "Experimental Analysis of Attacks on Next Generation Air Traffic Communication", ACNS 2013 (S1) | ghost injection and trajectory modification |
| Strohmeier, Lenders, Martinovic, "On the Security of the Automatic Dependent Surveillance-Broadcast Protocol", IEEE COMST 2015 (S2) | attack taxonomy |
| Costin, Francillon, "Ghost in the Air(Traffic)", Black Hat USA 2012 (S3) | practical ghost aircraft |
| "ADS-B Message Injection Attacks Dataset", Mendeley Data (S4) | labeling scheme and attack names |
| Ngamboe Mvogoe et al., arXiv 2025 (S5) | gradual drift magnitudes |
| Strohmeier et al.; Ying et al. (S8, S9) | RSSI and single-transmitter attacker model |
| Rappaport, *Wireless Communications* (S10) | log-distance path loss |
| dump1090-fa `track.c` speed check (S11) | `passes_speed_gate` |
| Kaufman et al., "Leakage in Data Mining" (S16); Fawcett, "An introduction to ROC analysis" (S22) | leakage probe |
| Ed Williams, Aviation Formulary (S20); FAA NASR airport data (S21) | geodesy; simulator airports |

Paper claims marked `checked` in the registry were read from abstracts only (arXiv and
Mendeley are blocked from the build environment); a full-text check is still open.

## Research papers

Detection methods and their papers are cited in `.planning/REQUIREMENTS.md` (method
library, DET-01..05) and `.planning/research/FEATURES.md`. From Phase 4 each method's config
file carries its own citation block.
