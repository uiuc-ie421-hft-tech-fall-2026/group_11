# Credits and sources

Project rule (Matthew, 2026-12-10): **cite everything**, and above all credit work reused
from previous class groups. See `.planning/CONVENTIONS.md` for how to cite.

## Work from previous class groups

### Group 5, "Real-time ADS-B Tracking and Collision Warning System" (UIUC IE 421, Spring 2025)

Team: **Kaan Yigit** (lead), **Jonathan Wang**, **Maison Wu**, **Bartu Koksal**.
Their Cesium globe (Express `server.js`, `public/`, aircraft models chosen by type, collision
warning panel) is the target visualization for this project (professor's choice, 2026-12-10).

| What | Where it is used here |
|------|-----------------------|
| The 3D Cesium globe and its server | Copied into `web/` (2026-12-10, Matthew approved copying with credit) and fed by the decoder in Phase 4. Files we changed carry a header naming Group 5 and marking each Group 11 change; `web/README.md` lists the changes. |
| Their 3D aircraft models (`.glb`) | All kept in `web/public/models/` in this private repository (Matthew's request, 2026-12-10). Each model's origin and license is in `web/MODELS.md`; some come from the Fab marketplace and may not allow redistribution, so check before making the repository public. |
| Their aircraft record shape (dump1090 aircraft.json field names plus `icaoType`) | The reason the decoder feed is readsb's aircraft.json (`.planning/research/PIPELINE.md` section 6). |

The original folder has no license file (its `package.json` says ISC, npm's default). The copy
in `web/` was made on 2026-12-10 with Matthew's approval.

### Group 10, "Hesperus" (UIUC, Spring 2025)

Only their sample data is kept: [`fixtures/hesperus/test.txt`](fixtures/hesperus/), with their
license. The rest of their project (folder `group_10_project-main/`) was removed on 2026-12-11 at
Matthew's request, since Group 5's globe is the target; it is in the git history at commit
`190e4bc`.
License: MIT, Copyright (c) 2025 Derek Warner ([`fixtures/hesperus/LICENSE`](fixtures/hesperus/LICENSE)).
Team, as listed in their `README.md` and `final_report.md`:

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
| Sample data `cesium_app/src/test.txt` (aircraft.json records from their receiver), now `fixtures/hesperus/test.txt` | Converted by `backend/src/adsb_trust/ingest/hesperus_json.py` into `fixtures/recordings/hesperus_testtxt/`; used by the converter tests and the parked spoofing suite. |
| The Cesium/Vite globe (`cesium_app/`) | No longer used (Group 5's globe replaced it on 2026-12-10); removed from the repo 2026-12-11. |
| `test.txt` field statistics (which fields and identity combinations real aircraft send, number formatting, RSSI distribution, speeds and altitudes) | Parked spoofing suite: measured by `SpoofingTestSuite/backend/src/spoof_suite/sim/profile.py` into `SpoofingTestSuite/fixtures/profiles/hesperus_testtxt.profile.json`; drives its traffic simulator and makes injected spoofs look like real data. sources.toml S18. |
| `test.txt` as a scenario base | Parked spoofing suite: attack scenarios can be built on `fixtures/recordings/hesperus_testtxt/` (`spoofsuite inject`). |
| The WebSocket protocol of `cesium_app/src/dummy-dump1090-server.js` and `services/ws.js` (`/ws`, `topic: "aircraft"`, ping/pong) | `SpoofingTestSuite/docs/protocol/ws-v1.md` extends it (parked). |

### Group 9 (IE 421, same term as us)

Not reused. Listed because the project is scoped to avoid overlapping their work
(`.planning/PROJECT.md`, Constraints).

## Specifications and formats

| Source | Used for |
|--------|----------|
| FlightAware dump1090-fa, `net_io.c` (https://github.com/flightaware/dump1090) | Beast framing, `0x1A` escaping, heartbeat frame, signal byte encoding (`round(sqrt(power) * 255)`, hence `20*log10(byte/255)`), SBS (port 30003) field layout and local-time behaviour. |
| Ed Williams, "Aviation Formulary V1.47" (https://edwilliams.org/avform147.htm) | Point at a distance and course on a sphere, for the made-up flight paths in `adsb_trust/iq/traffic.py`. |
| Jetvision, "Mode-S Beast: Data Output Formats" (https://wiki.jetvision.de/wiki/Mode-S_Beast:Data_Output_Formats) | Beast frame types and escape rule (cross-check). |
| dump1090-fa `README-json.md` (same repository) | Meaning of aircraft.json fields (`seen`, `seen_pos`, `rssi`, `nic`, `nac_p`, ...). |
| Junzi Sun, *The 1090 Megahertz Riddle: A Guide to Decoding Mode S and ADS-B Signals*, 2nd ed., TU Delft OPEN Publishing, 2021 (https://mode-s.org/decode/) | Mode S / ADS-B message structure, CPR position encoding, and the 1090ES waveform (preamble timing, pulse-position bits) used by the synthetic IQ generator (`adsb_trust/iq/synth.py`), and the DF17 identification, airborne position (CPR) and velocity encodings and CRC used to make moving test aircraft (`adsb_trust/iq/traffic.py`). The example frames in `fixtures/captures/sample.beast` and in synthetic IQ are the worked examples from this book and the pyModeS documentation. |

## Antenna calibration (`adsb_trust/calib/`)

| Source | Used for |
|--------|----------|
| NGA.STND.0036, "Department of Defense World Geodetic System 1984", 2014; B. Hofmann-Wellenhof et al., *GNSS*, Springer, 2008 | Latitude/longitude to metres and back (`geo.py`). |
| D. W. Allan, "Time and Frequency (Time-Domain) Characterization, Estimation, and Prediction of Precision Clocks and Oscillators", IEEE Trans. UFFC 34(6), 1987 | Receiver clock model (`sim.py`). |
| M. A. Fischler and R. C. Bolles, "Random Sample Consensus", Comm. ACM 24(6), 1981 | Clock line fit that ignores wrong pairs (`match.py`). |
| M. Strohmeier et al., "Bringing up OpenSky", IPSN 2014 | Synchronising receivers from messages they both hear (`match.py`). |
| W. H. Foy, "Position-Location Solutions by Taylor-Series Estimation", IEEE Trans. AES-12(2), 1976 | Position from time differences by least squares (`solve.py`). |
| D. W. Marquardt, J. SIAM 11(2), 1963; P. J. Huber, Ann. Math. Stat. 35(1), 1964; B. Triggs et al., "Bundle Adjustment: A Modern Synthesis", 2000 | Damping, outlier weights, and solving antennas and aircraft corrections together (`solve.py`). |
| Professor David Lariviere, 2026-12-14 | The idea: calibrate antenna positions from aircraft fully stopped at the gate. |

## Pipeline tools and sources (refocus, 2026-12-10)

Full list with dates and how far each was checked: `.planning/research/PIPELINE.md`.

| Source | Used for |
|--------|----------|
| readsb, wiedehopf fork (https://github.com/wiedehopf/readsb), GPL-3.0-or-later | Default decoder and the merger for two decoders (`adsb_trust/pipeline/`): reads IQ from stdin or a FIFO, serves Beast/SBS/aircraft.json. Built from commit 5a43f40 by `scripts/build-decoders.sh` (locally and in CI); run as a separate program, not copied into this repo. Its `convert.c` scaling defines our IQ formats (`adsb_trust/iq/formats.py`). |
| FlightAware dump1090-fa (https://github.com/flightaware/dump1090), GPL-2.0-or-later | Alternative decoder (`[[decoder]] kind = "dump1090-fa"`), built from commit 465e063 by `scripts/build-decoders.sh`; run as a separate program, not copied into this repo. |
| Analog Devices libiio / `iiod` and libiio-utils 0.25 (`iio_attr`, `iio_readdev`) (https://github.com/analogdevicesinc/libiio), LGPL-2.1-or-later (library) / GPL-2.0 (utilities) | Live IQ input from the Pluto+ (`adsb_trust/iq/source.py`): run as separate programs, not bundled. |
| Analog Devices AD9361 Linux driver documentation (https://analogdevicesinc.github.io/linux/drivers/iio-transceiver/ad9361.html) | Attribute names used to tune the Pluto+ (RX LO frequency, sampling frequency, gain control mode). |
| SigMF specification (https://github.com/sigmf/SigMF/blob/main/sigmf-spec.md) | Reading `.sigmf-meta` datatype, sample rate and centre frequency (`adsb_trust/iq/files.py`). |
| GNU Radio File Sink (https://wiki.gnuradio.org/index.php/File_Sink) | The `cf32` complex-float file format we convert from. |
| mbuffer, Thomas Maier-Komor (https://man.archlinux.org/man/mbuffer.1.en), GPL-3.0 | Buffers and splits the IQ stream to the raw-IQ file and the decoder(s) (professor's suggestion; `adsb_trust/pipeline/commands.py`). |
| tar1090-db, csv branch, wiedehopf (https://github.com/wiedehopf/tar1090-db/tree/csv), built from the Mictronics aircraft database (https://www.mictronics.de/aircraft-database/) | readsb `--db-file`: registration and type in aircraft.json. Fetched by `scripts/fetch-aircraft-db.sh`, not committed (no license stated). The test fixture `backend/tests/pipeline/fixtures/aircraft-mini.csv.gz` holds 42 rows from it (commit 33dd01d, 2026-12-07): the two aircraft in the synthetic IQ plus 40 rows because readsb ignores database files under 1000 bytes. |
| PostgreSQL (https://www.postgresql.org) | Planned database engine. |
| E. F. Codd, "Further Normalization of the Data Base Relational Model", IBM RJ909, 1971 | What "normalized" means in the database design. |

## Software

| Library | License | Used for |
|---------|---------|----------|
| pyModeS 3.7.0, Junzi Sun et al. (https://github.com/junzis/pyModeS) | GPL-3.0 | Decoding Mode S frames and CPR position pairs. Because of this dependency the backend package is GPL-3.0-or-later. |
| pydantic 2.14.4 (https://docs.pydantic.dev) | MIT | Manifest model and JSON Schema generation. |
| NumPy 2.5.5 (https://numpy.org) | BSD-3-Clause | IQ sample conversion, levels and synthetic IQ (`adsb_trust/iq/`); in the parked spoofing suite, seeded random numbers for the simulator and injector (sources.toml S13). |
| scikit-learn 1.10.0 (https://scikit-learn.org) | BSD-3-Clause | Parked spoofing suite: leakage probe (gradient boosting, GroupKFold, AUROC). Pedregosa et al., JMLR 12, 2011 (S15). |
| Typer 0.29.3 (https://typer.tiangolo.com) | MIT | `adsbt` command line. |
| pytest, Hypothesis, mypy, ruff, import-linter, pytest-cov, uv, hatchling | various OSS | Testing, type checking, linting, packaging. |
| Playwright for Python 1.66.0 (https://playwright.dev/python/) | Apache-2.0 | Headless browser test of the globe (`backend/tests/web/`). |
| CesiumJS 1.129 (https://cesium.com/platform/cesiumjs/), Express 5, dotenv | Apache-2.0, MIT, BSD-2-Clause | Group 5's choices for the globe (`web/package.json`); not changed by us. |
| Natural Earth II imagery bundled with CesiumJS (https://www.naturalearthdata.com/) | public domain | Offline base map when there is no Cesium Ion token. |

Versions were checked on PyPI on 2026-12-10 (`.planning/research/STACK.md`).

## Parked spoofing suite sources (old Phase 2: spoof injection and answer key)

The full list, with what each source is used for and how far it was checked, is the
registry `SpoofingTestSuite/backend/src/spoof_suite/sources.toml` (keys S1-S22), mirrored in
`SpoofingTestSuite/planning/phases/02-spoof-injection-and-answer-key/02-RESEARCH.md`. Every attack spec in
`SpoofingTestSuite/configs/attacks/` has a `[cite]` block naming its keys, and every attack class lists its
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

Spoofing-detection methods and their papers (parked) are cited in
`SpoofingTestSuite/planning/REQUIREMENTS.md` (method library, DET-01..05) and
`SpoofingTestSuite/planning/research/FEATURES.md`.
