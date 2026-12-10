# SpoofingTestSuite (parked)

This folder holds the ADS-B spoofing work that was the project's first focus. On 2026-12-10 Matthew
refocused the project on the live pipeline (IQ source → decoder → globe → database), following the
professor's priorities, and moved everything spoofing-specific here. Nothing was deleted, the code
still works and its tests pass (run them by hand; it has no CI job since 2026-12-10), so it can be picked up again once real traffic is stored in the
database (requirement ANA-02 in `/.planning/REQUIREMENTS.md`).

## What is here

| Path | What it is |
|------|------------|
| `backend/` | Python package `spoof_suite`, CLI `spoofsuite`. Depends on the core package `adsb_trust` in `/backend` (canonical format, recordings, converters). |
| `backend/src/spoof_suite/sim/` | Traffic simulator whose field statistics come from Group 10's `test.txt` |
| `backend/src/spoof_suite/injector/` | Five cited attacks (ghost, path shift, drift, replay, duplicate ICAO) and the answer-key writer |
| `backend/src/spoof_suite/scenarios/` | Suites with dev/test split, clean runs, hard negatives; the leakage probe |
| `backend/src/spoof_suite/plugin_api/`, `verdict.py` | Detector plugin contract, verdict contract, mock detector |
| `backend/src/spoof_suite/sources.toml` | Citation registry S1-S22 |
| `configs/` | Attack specs, suite configs, simulator configs |
| `docs/` | Attacks, answer key, simulator, suites, plugin contract, WebSocket verdict protocol, JSON Schemas |
| `fixtures/` | Field profile measured from `test.txt`, committed mock verdict stream |
| `planning/` | The old plan, requirements and roadmap, the completed Phase 2 plans, and the original research |

## Run it

Python 3.12+ and [uv](https://docs.astral.sh/uv/). From the repository root:

```bash
cd SpoofingTestSuite/backend
uv sync
uv run spoofsuite --help

# 5 minutes of benign traffic, then three ghost aircraft and a 2 km path shift
uv run spoofsuite synth ../configs/synth/chicago-5min.toml --seed 1 --out ../../data/recordings/sim5
uv run spoofsuite inject ../../data/recordings/sim5 \
  --spec ../configs/attacks/ghost-t2.toml --spec ../configs/attacks/path-shift-2km-t1.toml \
  --seed 7 --out ../../data/scenarios/demo

# Build the CI suite and run the leakage probe (about 4 minutes)
uv run spoofsuite suite build ../configs/suites/ci-mini.toml --out ../../data/suites/ci-mini
uv run spoofsuite leakage-probe ../../data/suites/ci-mini

uv run pytest -q -m "not slow" --cov    # 151 tests, 98% coverage (gate 90%)
```

Recordings in the common format are made with the core CLI (`adsbt convert ...`, see the
top-level README).

## Credits

The simulator's field statistics and the base recording come from **Group 10's Hesperus** project
(UIUC, Spring 2025; Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT). Attack
designs cite their papers in `backend/src/spoof_suite/sources.toml` and in each attack spec. Full
credits: `/CREDITS.md`.
