# ADS-B Spoofing Test Suite and Live Trust Globe

**UIUC Group 11.** A test suite for published ADS-B spoofing-detection algorithms, and a
live 3D globe that shows the winning algorithm at work.

ADS-B is the radio broadcast in which aircraft announce who they are and where they are.
It has no authentication, so anyone with a cheap transmitter can make fake aircraft appear
or move real ones (Schafer et al., ACNS 2013; Costin and Francillon, Black Hat 2012;
Strohmeier et al., IEEE COMST 2015). Many detection methods have been published, but they
are rarely compared on the same data. This project does that:

```
 recording / feed ──► 1. INGEST ──► 2. INJECT + TRACK ──► 3. RUN PLUGIN ──► 4. SCORE vs ANSWER KEY
                                         │ answer key ───────────────────────────────▲
                                                                                      │
                         method library (published papers) ──► compare ──► winner ──► live globe
```

1. **Ingest** standard ADS-B data (dump1090 Beast and SBS feeds, aircraft.json snapshots)
   into one common format.
2. **Inject** spoofs (ghost aircraft, shifted paths, slow drift, replays, duplicate
   addresses) and record every message that was added or changed. That record is the
   answer key.
3. **Run** whichever detection algorithm is plugged in. Each published method is its own
   plugin with a cited config.
4. **Score** its alerts against the answer key: what it caught, what it missed, how many
   real aircraft it wrongly flagged, and how fast it noticed.

The best method by a written rule then colors aircraft by trust on a live Cesium globe, fed
by a fake dump1090 feed now and by our professor's receiver later. Everything is software:
spoofs exist only as data in files and feeds, and nothing is ever transmitted.

## Status

| Phase | What it delivers | Status |
|-------|------------------|--------|
| 1. Contracts and ingest | Common recording format, converters, detector plugin and verdict contract, mock verdict stream | **Done** |
| 2. Spoof injection and answer key | Traffic simulator, five attack types, answer key, suites `ci-mini` and `core-v1`, leakage probe | **Done** |
| 3. Plug-in runner and scoring | Run any detector over a suite and grade it; baseline detectors check the grader | Next |
| 4. Published method library | Kalman plausibility, duplicate ICAO, NIC/NACp, RSSI and an ensemble as cited plugins; leaderboard; rule that picks the live method | Planned |
| 5. Live pipeline and globe | Fake dump1090 feed, relay, Group 10's Cesium globe colored by trust, alerts with reasons | Planned (plan written) |
| 6. Replay and run viewer | Scrub stored runs on the globe with the answer key overlaid | Planned |

Full roadmap: [`.planning/ROADMAP.md`](.planning/ROADMAP.md). Requirements:
[`.planning/REQUIREMENTS.md`](.planning/REQUIREMENTS.md).

## Install

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (`brew install uv` on
macOS). The legacy globe demo also needs Node.js (tested with Node 22).

```bash
git clone https://github.com/mguerra5/group-11-adsb-spoofing.git
cd group-11-adsb-spoofing
uv sync --project backend      # creates backend/.venv from the pinned uv.lock
uv run --project backend adsbt --help
```

All commands below are run from the repository root. Output goes under `data/`, which is
gitignored. To save typing, `alias adsbt="uv run --project backend adsbt"` and drop the
prefix.

## Try it

Every command in this section was run on a clean checkout on 2026-12-10, and the printed
output shown is what it printed.

### 1. Convert ADS-B data into the common format

```bash
# Group 10's real aircraft.json sample (no timestamps in the file, so time is inferred)
uv run --project backend adsbt convert hesperus-json group_10_project-main/cesium_app/src/test.txt \
  --out data/recordings/hesperus_testtxt
# wrote data/recordings/hesperus_testtxt: 1331 observations, 204 aircraft (skipped: stale_positions=311, stale_snapshots=726)

# Hand-made dump1090 captures (textbook frames, so flagged synthetic)
uv run --project backend adsbt convert beast fixtures/captures/sample.beast \
  --out data/recordings/sample_beast --synthetic
# wrote data/recordings/sample_beast: 35 observations, 4 aircraft (skipped: heartbeats=1, status_frames=1, bad_crc=1, dropped_bytes=5)

uv run --project backend adsbt convert sbs fixtures/captures/sample.sbs \
  --out data/recordings/sample_sbs --synthetic
# wrote data/recordings/sample_sbs: 48 observations, 3 aircraft (skipped: bad_lines=2)
```

Each recording is a folder with `obs.jsonl` (one observation per line) and `manifest.json`
(source file, sha256, receiver, synthetic flag, counts). The converted `test.txt` is
byte-identical to the committed copy in `fixtures/recordings/hesperus_testtxt/`. Format:
[`docs/recording-format.md`](docs/recording-format.md).

### 2. Simulate traffic and inject spoofs

`test.txt` covers only about 9 seconds, so the suites run on simulated benign traffic whose
field statistics are measured from that real sample
([`docs/simulator.md`](docs/simulator.md)).

```bash
# 5 minutes of benign traffic around Chicago
uv run --project backend adsbt synth configs/synth/chicago-5min.toml --seed 1 \
  --out data/recordings/sim5
# wrote data/recordings/sim5: 24439 observations, 33 aircraft

# Add three ghost aircraft and shift one real aircraft's path by 2 km
uv run --project backend adsbt inject data/recordings/sim5 \
  --spec configs/attacks/ghost-t2.toml --spec configs/attacks/path-shift-2km-t1.toml \
  --seed 7 --out data/scenarios/demo
# wrote data/scenarios/demo: 26650 observations, 4 attacks, 2211 injected and 880 modified messages
```

The scenario folder holds the spoofed `obs.jsonl` (what a detector sees) and, separately,
`truth/labels.jsonl` and `truth/truth.json` (the answer key a detector never sees). The same
inputs and seed give byte-identical files; a different seed gives different ones. Attack
types and tiers: [`docs/attacks.md`](docs/attacks.md). Answer key:
[`docs/answer-key.md`](docs/answer-key.md).

### 3. Build a suite and run the leakage probe

A suite is a named set of scenarios with a dev/test split, clean runs and hard negatives
(normal maneuvers and signal dropouts that must not raise alerts).

```bash
uv run --project backend adsbt suite build configs/suites/ci-mini.toml --out data/suites/ci-mini
# data/suites/ci-mini: 32 built, 0 cached, 0 skipped
uv run --project backend adsbt suite list data/suites/ci-mini

# Can injected messages be told apart by formatting artifacts rather than behavior?
uv run --project backend adsbt leakage-probe data/suites/ci-mini --out data/suites/ci-mini/leakage.json
# drift      pass  auroc=0.5309
# dup_icao   pass  auroc=0.5893
# ghost      pass  auroc=0.5527
# path_shift pass  auroc=0.5283
# replay     pass  auroc=0.3909
# positive control auroc=1.0
# leakage probe passed
```

Building `ci-mini` and probing it takes about 4 minutes. `core-v1.toml` (239 scenarios) is
the main evaluation suite and takes longer. Details:
[`docs/suites.md`](docs/suites.md).

### 4. Mock verdict stream (for the live globe work)

Real detectors arrive in Phases 3 and 4. Until then the live track develops against a
deterministic fake stream that follows the verdict schema.

```bash
uv run --project backend adsbt mock-verdicts data/recordings/hesperus_testtxt \
  --out data/verdicts/hesperus.mock.jsonl
# wrote data/verdicts/hesperus.mock.jsonl: 1331 verdicts
```

The output matches the committed `fixtures/verdicts/hesperus_testtxt.mock.verdicts.jsonl`.
Contracts: [`docs/plugin-contract.md`](docs/plugin-contract.md) (detector plugin and
verdict), [`docs/protocol/ws-v1.md`](docs/protocol/ws-v1.md) (WebSocket messages to the
globe), JSON Schemas in [`docs/schema/`](docs/schema/). A minimal detector to copy is in
[`backend/examples/minimal_detector.py`](backend/examples/minimal_detector.py).

### 5. Run the tests

```bash
cd backend
uv run pytest -q -m "not slow" --cov     # 244 tests, 98% line coverage (CI gate: 90%)
uv run pytest -q -m slow                 # type-checker contract tests (3)
uv run ruff check . && uv run ruff format --check .
uv run mypy src && uv run mypy --strict examples
uv run lint-imports                      # layer rules, e.g. detectors can never import the answer key
uv run adsbt schema check                # committed JSON Schemas match the code
```

The unit tests take about 5 minutes. CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))
runs all of the above plus the `ci-mini` build and leakage probe on every push.

### 6. Legacy globe demo (Group 10's Hesperus)

The live globe will extend Group 10's Cesium app in Phase 5. Their original demo replays
`test.txt` over a WebSocket. It needs internet access (Cesium loads from cesium.com) and a
free [Cesium Ion](https://ion.cesium.com/) access token for terrain and the plane model.

```bash
cd group_10_project-main && npm ci                        # installs ws for the dummy server
node cesium_app/src/dummy-dump1090-server.js              # terminal 1: ws://localhost:8080/ws

cd group_10_project-main/cesium_app && npm ci             # terminal 2
echo "VITE_API_KEY=<your Cesium Ion token>" > .env
npm run dev                                               # open http://localhost:5173
```

What we checked: the dummy server starts and streams `{"topic":"aircraft",...}` messages
from `test.txt`, and `npm run dev` serves the page. We could not check the rendered globe
because our test machine cannot reach cesium.com, so try it on a laptop with internet.
`npm run build` fails on this legacy code (top-level await with Vite's default build
target), so use `npm run dev`. The folder is kept read-only; Phase 5 copies the globe into
`web/` and fixes it there.

## Repository layout

| Path | What it is |
|------|------------|
| `backend/` | Python package `adsb_trust` and the `adsbt` command line |
| `configs/` | Receiver location, synth configs, attack specs (each with citations), suite configs |
| `docs/` | Formats, contracts, attacks, simulator, suites, JSON Schemas |
| `fixtures/` | Small committed inputs: converted `test.txt`, hand-made Beast/SBS captures, field profile, mock verdicts |
| `data/` | Your local recordings, scenarios and runs (gitignored) |
| `group_10_project-main/` | Group 10's Hesperus project, unchanged (MIT) |
| `.planning/` | Project plan, requirements, roadmap, research and per-phase plans |

## Credits and sources

This project builds on **Group 10's Hesperus** (UIUC, Spring 2025; Derek Warner, Vani
Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT license, (c) 2025 Derek Warner). From
them we reuse the `test.txt` sample recording, the Cesium/Vite globe and its WebSocket
protocol. Their project is kept as is in [`group_10_project-main/`](group_10_project-main/).

Every format, attack, library and data set we use is cited. The full list is in
[`CREDITS.md`](CREDITS.md), and the machine-readable source registry that attack specs and
the answer key point to is
[`backend/src/adsb_trust/sources.toml`](backend/src/adsb_trust/sources.toml). Main sources:

- Attacks: M. Schafer, V. Lenders, I. Martinovic, "Experimental Analysis of Attacks on Next
  Generation Air Traffic Communication", ACNS 2013 (S1); M. Strohmeier, V. Lenders,
  I. Martinovic, "On the Security of the Automatic Dependent Surveillance-Broadcast
  Protocol", IEEE Communications Surveys & Tutorials 17(2), 2015 (S2); A. Costin,
  A. Francillon, "Ghost in the Air(Traffic)", Black Hat USA 2012 (S3).
- Message formats: J. Sun, *The 1090 Megahertz Riddle*, 2nd ed., TU Delft OPEN Publishing,
  2021 (https://mode-s.org/decode/); FlightAware dump1090-fa `net_io.c` for Beast and SBS
  framing (https://github.com/flightaware/dump1090).
- Decoding: pyModeS 3.7.0 by Junzi Sun et al. (https://github.com/junzis/pyModeS).

How we cite: [`.planning/CONVENTIONS.md`](.planning/CONVENTIONS.md).

## License

The backend is GPL-3.0-or-later because it depends on pyModeS (GPL-3.0). Group 10's code in
`group_10_project-main/` stays under its own MIT license.
