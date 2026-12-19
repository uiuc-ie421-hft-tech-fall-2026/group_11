# Live ADS-B Pipeline: IQ to Globe and Database

**UIUC Group 11 (IE 421).** Raw radio samples from a software-defined radio go through an
off-the-shelf decoder, the decoded aircraft appear on a 3D globe in real time, and every decoded
message is written to a normalized SQL database at the same time, so data can be kept 24/7 from
several antennas and receivers.

```
                                         ┌──► globe (Group 5's Cesium app, real time)
 IQ source ──► (split) ──► decoder ──────┤
 file replay     │        (readsb)       └──► database writer ──► PostgreSQL (normalized)
 or TCP from     └──► raw IQ to disk
 the Pluto+ SDR
```

In plain words: aircraft broadcast ADS-B messages ("I am A1B2C3, I'm here, at this altitude").
Our professor's Pluto+ radios record the raw radio signal around 1090 MHz as IQ samples. A
**decoder** (readsb or dump1090-fa, not our own: Group 9 builds decoders) turns IQ into messages.
For now we replay a recorded IQ file at real speed so it behaves like a live radio; later the same
pipeline reads a live Pluto+ over TCP. The globe is Group 5's Spring 2025 app. The **database** is
the main thing we build: "normalized" means each receiver, antenna, aircraft and callsign is stored
once and the millions of messages refer to them, which keeps a database that runs all day small and
consistent.

The project started as a spoofing-detection test suite. That work is parked, intact and tested, in
[`SpoofingTestSuite/`](SpoofingTestSuite/README.md).

## Status

| Phase | What it delivers | Status |
|-------|------------------|--------|
| 1. Contracts and ingest | Common message format and readers for the decoder's outputs (Beast, SBS, aircraft.json) | **Done** |
| 2. IQ replay source | Play a recorded IQ file at real speed to a pipe or socket; live Pluto+ by config | **Done** |
| 3. Decoder and stream splitting | readsb decodes the IQ stream; raw IQ saved to disk at the same time (pipes, FIFOs, mbuffer) | **Done** |
| 4. Live globe (Group 5) | Group 5's globe copied in with credit, showing decoded aircraft in real time | **Done** |
| 5. Normalized database | PostgreSQL schema, migrations, batch loader, example queries ([docs/database.md](docs/database.md)) | Done |
| 6. Live database writer, 24/7 | Database writes in parallel with the globe; reconnects, many receivers, hourly partitions, health | Works; long-run test and status page to do |
| 11. Database API | Read-only API for the globe: trails, aircraft details, tracks, health ([docs/api.md](docs/api.md)) | Done |
| 12. Trails and click panel | Trails behind every aircraft; one click shows its history from the database | Done |
| 15. Position prediction | Score predictors on stored tracks; dead reckoning, turns, Kalman ([docs/prediction.md](docs/prediction.md)) | Done (predicted path of the clicked aircraft on the globe) |
| 16. Antenna geometry | Measure every message on both antennas with the aircraft's position; fit the antennas from aircraft ([docs/geometry.md](docs/geometry.md)) | In progress (16-01, 16-02 done: antennas found about 600 m west of Willis Tower, 3.83 m apart) |
| 17. Signal direction | Does each signal come from where its aircraft claims? On the globe ([docs/signal.md](docs/signal.md)) | In progress (17-01 done: direction and strength checks, measured on made-up fakes) |
| 18. Spoofing detector | Fake aircraft added to the IQ in software, caught live with reasons | Planned |

Plan: [`.planning/ROADMAP.md`](.planning/ROADMAP.md),
[`.planning/REQUIREMENTS.md`](.planning/REQUIREMENTS.md),
[`.planning/PROJECT.md`](.planning/PROJECT.md). Research for Phases 2-6:
[`.planning/research/PIPELINE.md`](.planning/research/PIPELINE.md).

Beside the database work, a **calibration drift** report compares our antennas using aircraft stopped
at the gate (Phases 7-10, done): [`docs/drift.md`](docs/drift.md), results in [`report.md`](report.md).

## Install

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (`brew install uv` on
macOS). Group 5's globe in `web/` needs Node.js (tested with Node 22).

```bash
git clone https://github.com/mguerra5/group-11-adsb-spoofing.git
cd group-11-adsb-spoofing
uv sync --project backend      # creates backend/.venv from the pinned uv.lock
uv run --project backend adsbt --help
```

All commands below are run from the repository root. Output goes under `data/`, which is
gitignored. To save typing, `alias adsbt="uv run --project backend adsbt"` and drop the
prefix.

## Quick start: our two-antenna recording

Watch the recording on the globe, and check the two antennas for drift. Run on macOS on 2026-12-16.

```bash
# once: build readsb (Linux packages: section 3 below; macOS needs the Xcode tools, pkg-config and zstd)
scripts/build-decoders.sh readsb && export PATH="$PWD/.tools/bin:$PATH"
(cd web && npm ci)

# once: put the recording where the configs expect it (a link is enough, it is never unpacked)
mkdir -p data/iq
ln -s ~/Downloads/20261208T211731.461248969_rx1_and_rx2.tar.gz data/iq/rx1_and_rx2.tar.gz
```

**Globe**, in three terminals, then open http://localhost:8001. The third fills the "Antenna calibration"
panel (bottom left); the first line comes after about a minute:

```bash
(cd web && node server.js)
uv run --project backend adsbt pipeline up configs/recording.toml    # real speed, repeats until Ctrl-C
uv run --project backend adsbt drift run configs/drift.toml --speed 1 --out data/live/drift.jsonl
```

**Drift report**, about 2 minutes for the 19.5 minute recording:

```bash
uv run --project backend adsbt drift run configs/drift.toml --out data/drift.jsonl
#    window (s) stream      phase      gain      time  planes  notes
#          0-30 rx2       +0.0 deg +0.00 dB   +0.0 ns       3  baseline starts here
#         30-60 rx2       -2.2 deg +0.15 dB   -0.7 ns       3
```

Another recording: change `path` and `member` in `configs/recording-source.toml` (globe) and
`configs/drift-rx1.toml`, `configs/drift-rx2.toml` (drift). More antennas, limits and live input are
set in `configs/drift.toml`. No recording at hand: `adsbt drift sim data/drift/demo` makes one with
known drift; then run `adsbt drift run data/drift/demo/drift.toml`.

## Try it

Every command in this section was run on a clean checkout of `main` on 2026-12-11 (Ubuntu 24.04),
and the printed output shown is what it printed.

### 1. Convert decoder output into the common format

The decoder serves Beast (binary, port 30005) and SBS (text, port 30003); readsb and dump1090
also write aircraft.json snapshots. All three convert into one format, which the database loader
(Phase 5) will read.

```bash
# Group 10's real aircraft.json sample (no timestamps in the file, so time is inferred)
uv run --project backend adsbt convert hesperus-json fixtures/hesperus/test.txt \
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

### 2. Replay IQ like a live radio

```bash
# Synthetic ADS-B IQ with a known answer, then play it at real speed
uv run --project backend adsbt iq synth data/iq/synth --seconds 2
# wrote data/iq/synth: 4800000 samples (2 s), 576 bursts
uv run --project backend adsbt iq replay data/iq/synth \
  | readsb --device-type ifile --ifile - --iformat SC16Q11 --raw      # 576 frames in about 2 s

# Or serve it over TCP, like a networked SDR, and read it back
uv run --project backend adsbt iq serve data/iq/synth --port 31001 --loop
uv run --project backend adsbt iq read 127.0.0.1:31001 | readsb --device-type ifile --ifile - --iformat SC16Q11 --raw
```

readsb comes from `scripts/build-decoders.sh` (next section). Everything else, including
formats, the source config for a live Pluto+, and what was measured: [`docs/iq.md`](docs/iq.md).

### 3. Decode it live and save the raw IQ (the pipeline)

One command runs IQ source → saved raw IQ → readsb, set up by
[`configs/pipeline.toml`](configs/pipeline.toml) (which IQ source, which decoder, ports,
saving on or off).

```bash
# once: build readsb and dump1090-fa at pinned commits (about 10 s), and mbuffer from apt
sudo apt-get update && sudo apt-get install -y build-essential pkg-config libzstd-dev zlib1g-dev libncurses-dev mbuffer
scripts/build-decoders.sh && export PATH="$PWD/.tools/bin:$PATH"
scripts/fetch-aircraft-db.sh       # optional: aircraft registration and type (tar1090-db)

uv run --project backend adsbt iq synth data/iq/synth --seconds 5 --lead-in 2
uv run --project backend adsbt pipeline plan configs/pipeline.toml   # show the commands only
uv run --project backend adsbt pipeline up configs/pipeline.toml --name demo
# ready: Beast 127.0.0.1:30005, SBS 127.0.0.1:30003, aircraft.json in data/live/json
# raw IQ saved under data/iq/captures/demo
```

The input file is 5 seconds long, so `pipeline up` stops on its own after about 7 seconds (readsb
logs "Abnormal exit" when its input ends; that is expected).

While it runs, `nc 127.0.0.1 30003` shows decoded messages
(`MSG,1,1,1,4840D6,...,KLM1023 ,...`), and `data/live/json/aircraft.json` lists the aircraft
with their type from the database (`4840d6` is an `F70`, `40621d` a `B77W`). The saved
`data/iq/captures/demo/samples.sc16q11` is byte-identical to the input. Two decoders merged,
why there are two mbuffers, and what was measured: [`docs/pipeline.md`](docs/pipeline.md).

### 4. Watch it on Group 5's globe

```bash
cd web && npm ci && node server.js        # http://localhost:8001 (no Cesium token needed)
# other terminal, repository root: six made-up aircraft flying around Chicago
uv run --project backend adsbt iq synth data/iq/synth --traffic --seconds 300 --lead-in 2
uv run --project backend adsbt pipeline up configs/pipeline.toml
# wrote data/iq/synth: 720000000 samples (300 s), 7512 bursts
# ready: Beast 127.0.0.1:30005, SBS 127.0.0.1:30003, aircraft.json in data/live/json
```

Open http://localhost:8001. The status line at the bottom left reads `Live: 6 aircraft` and the
data time, and the six test aircraft (`SYN001` to `SYN006`) appear near Chicago and move as the
5-minute recording plays. The page reads readsb's aircraft.json every second. Without a Cesium
Ion token it uses OpenStreetMap (offline: the coarse map bundled with Cesium); put `CESIUM_ION_TOKEN=...` in `web/.env`
(git-ignored) for Cesium's normal imagery. Group 5's original random-planes demo is at
http://localhost:8001/?demo=random. The synthetic IQ file is about 2.9 GB. What we changed in
Group 5's app and why: [`web/README.md`](web/README.md).

### 5. Write it to the database

With the pipeline running and Docker started:

```bash
docker compose up -d                              # PostgreSQL 16
uv run --project backend adsbt db migrate
uv run --project backend adsbt db write --beast 127.0.0.1:30005 --antenna ant1 --surface-ref KORD
```

Run one `db write` per antenna (both antennas of the recording: `configs/recording-rx2.toml`). To
see whether everything is flowing (messages per second, feed up or down, database lag, gaps):

```bash
uv run --project backend adsbt db health --json-dir data/live/json --watch 2
```

Tables, partitions, the rule for matching one message across antennas, and what happens on
restarts: [`docs/database.md`](docs/database.md).

For trails behind every aircraft on the globe and a history panel when you click one, start the
read-only database API ([`docs/api.md`](docs/api.md)); `web/server.js` passes `/api/*` to it:

```bash
uv run --project backend adsbt db import-aircraft-db   # once: registration and type
uv run --project backend adsbt api serve               # port 8002
```

### 6. Run the tests

```bash
cd backend
uv run pytest -q --cov                   # 277 tests, 96% line coverage (CI gate: 90%), about 1.5 min
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run lint-imports                      # layer rules
uv run adsbt schema check                # committed JSON Schemas match the code
```

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs all of the above on every
push, with readsb, dump1090-fa and mbuffer installed, so the end-to-end decoder tests run there
too (locally they are skipped when the programs are missing). The globe tests open the page in
headless Chromium and need `npm ci` in `web/` first.
The database tests need a server: `export ADSB_TEST_DSN=postgresql://adsb:adsb@localhost:5432/adsb`.

### 7. The parked spoofing suite

The spoof simulator, the five cited attacks, the answer key and the leakage probe still work and
are tested, but they are not in CI. How to run them: [`SpoofingTestSuite/README.md`](SpoofingTestSuite/README.md).

## Repository layout

| Path | What it is |
|------|------------|
| `backend/` | Python package `adsb_trust` and the `adsbt` command line (common format, converters, IQ source, database, database API) |
| `configs/` | Receiver location, IQ source (`iq-source.toml`), pipeline (`pipeline.toml`), the two-antenna recording (`recording.toml`, `recording-rx2.toml`), drift (`drift.toml`) |
| `docs/` | IQ source, pipeline, drift, database, database API, prediction, recording format, JSON Schemas |
| `scripts/` | Build readsb and dump1090-fa at pinned commits; fetch the aircraft database; database soak test |
| `web/` | Group 5's Cesium globe and Express server, fed by readsb (Phase 4) |
| `fixtures/` | Small committed inputs: Group 10's `test.txt` (MIT, in `fixtures/hesperus/`) and its converted form, hand-made Beast/SBS captures |
| `data/` | Your local recordings, IQ files and runs (gitignored) |
| `SpoofingTestSuite/` | Parked spoofing work: simulator, spoof injector, answer key, detector contract, old plan |
| `.planning/` | Project plan, requirements, roadmap, research and per-phase plans |


## Credits and sources

- **Group 5** (UIUC IE 421, Spring 2025; Kaan Yigit, Jonathan Wang, Maison Wu, Bartu Koksal):
  their "Real-time ADS-B Tracking and Collision Warning System" globe is our visualization. It
  is copied into [`web/`](web/README.md) with credit (Matthew approved, 2026-12-10), and every
  change we made is marked "Group 11" in the file and listed in `web/README.md`. Their folder
  has no license file (its `package.json` says ISC). Some of their aircraft models may not allow
  redistribution: check [`web/MODELS.md`](web/MODELS.md) before making the repository public.
- **Group 10's Hesperus** (UIUC, Spring 2025; Derek Warner, Vani Ramesh, Sirihaasa Nallamothu,
  Swetha Yegappan; MIT license, (c) 2025 Derek Warner): the `test.txt` sample recording used by our
  converter tests, copied with its MIT license to [`fixtures/hesperus/`](fixtures/hesperus/). The rest of their project was removed on 2026-12-11.
- Decoders: readsb (wiedehopf fork, GPL-3.0) and FlightAware dump1090-fa (GPL-2.0), run as
  separate programs. Formats: J. Sun, *The 1090 Megahertz Riddle*, 2nd ed., TU Delft OPEN
  Publishing, 2021 (https://mode-s.org/decode/); dump1090-fa `net_io.c` for Beast and SBS framing.
  Decoding in Python: pyModeS 3.7.0 by Junzi Sun et al.

Everything else, with licenses and dates checked: [`CREDITS.md`](CREDITS.md). How we cite:
[`.planning/CONVENTIONS.md`](.planning/CONVENTIONS.md).

## License

The backend is GPL-3.0-or-later because it depends on pyModeS (GPL-3.0). Group 10's `test.txt` in
`fixtures/hesperus/` stays under its own MIT license. Group 5's code and models in `web/` keep
their own terms (see above).
