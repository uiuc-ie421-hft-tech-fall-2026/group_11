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
| 2. IQ replay source | Play a recorded IQ file at real speed to a pipe or socket; live Pluto+ by config | **Done** (in review) |
| 3. Decoder and stream splitting | readsb decodes the IQ stream; raw IQ saved to disk at the same time (pipes, FIFOs, mbuffer) | Next |
| 4. Live globe (Group 5) | Group 5's globe copied in with credit, showing decoded aircraft in real time | Planned |
| 5. Normalized database | PostgreSQL schema, migrations, batch loader, example queries | Planned |
| 6. Live database writer, 24/7 | Database writes in parallel with the globe; reconnects, many receivers, partitions, health | Planned |

Plan: [`.planning/ROADMAP.md`](.planning/ROADMAP.md),
[`.planning/REQUIREMENTS.md`](.planning/REQUIREMENTS.md),
[`.planning/PROJECT.md`](.planning/PROJECT.md). Research for Phases 2-6:
[`.planning/research/PIPELINE.md`](.planning/research/PIPELINE.md).

## Install

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (`brew install uv` on
macOS). Group 10's legacy globe demo needs Node.js (tested with Node 22).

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

### 1. Convert decoder output into the common format

The decoder serves Beast (binary, port 30005) and SBS (text, port 30003); readsb and dump1090
also write aircraft.json snapshots. All three convert into one format, which the database loader
(Phase 5) will read.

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

readsb is not bundled yet (Phase 3 adds a build script); build it from
https://github.com/wiedehopf/readsb. Everything else, including formats, the source config for a
live Pluto+, and what was measured: [`docs/iq.md`](docs/iq.md).

### 3. Run the tests

```bash
cd backend
uv run pytest -q --cov                   # 140 tests, 99% line coverage (CI gate: 90%)
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run lint-imports                      # layer rules
uv run adsbt schema check                # committed JSON Schemas match the code
```

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs all of the above on every
push. The parked spoofing suite in `SpoofingTestSuite/` is not in CI; run its tests by hand.

### 4. Legacy globe demo (Group 10's Hesperus)

Group 10's globe is no longer the target (Group 5's is, from Phase 4), but their demo still
runs. It replays `test.txt` over a WebSocket. It needs internet access (Cesium loads from cesium.com) and a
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
target), so use `npm run dev`. The folder is kept read-only as credited legacy.

## Repository layout

| Path | What it is |
|------|------------|
| `backend/` | Python package `adsb_trust` and the `adsbt` command line (common format, converters, IQ source; database loader to come) |
| `configs/` | Receiver location, IQ source (`iq-source.toml`) |
| `docs/` | IQ source, recording format, JSON Schemas |
| `fixtures/` | Small committed inputs: converted `test.txt`, hand-made Beast/SBS captures |
| `data/` | Your local recordings, IQ files and runs (gitignored) |
| `SpoofingTestSuite/` | Parked spoofing work: simulator, spoof injector, answer key, detector contract, old plan |
| `group_10_project-main/` | Group 10's Hesperus project, unchanged (MIT) |
| `.planning/` | Project plan, requirements, roadmap, research and per-phase plans |

Coming: `web/` (Group 5's globe, Phase 4).

## Credits and sources

- **Group 5** (UIUC IE 421, Spring 2025; Kaan Yigit, Jonathan Wang, Maison Wu, Bartu Koksal):
  their real-time ADS-B tracking and collision warning globe is our target visualization and
  will be copied into `web/` with credit in Phase 4.
- **Group 10's Hesperus** (UIUC, Spring 2025; Derek Warner, Vani Ramesh, Sirihaasa Nallamothu,
  Swetha Yegappan; MIT license, (c) 2025 Derek Warner): the `test.txt` sample recording used by our
  converter tests; their project is kept as is in [`group_10_project-main/`](group_10_project-main/).
- Decoders: readsb (wiedehopf fork, GPL-3.0) and FlightAware dump1090-fa (GPL-2.0), run as
  separate programs. Formats: J. Sun, *The 1090 Megahertz Riddle*, 2nd ed., TU Delft OPEN
  Publishing, 2021 (https://mode-s.org/decode/); dump1090-fa `net_io.c` for Beast and SBS framing.
  Decoding in Python: pyModeS 3.7.0 by Junzi Sun et al.

Everything else, with licenses and dates checked: [`CREDITS.md`](CREDITS.md). How we cite:
[`.planning/CONVENTIONS.md`](.planning/CONVENTIONS.md).

## License

The backend is GPL-3.0-or-later because it depends on pyModeS (GPL-3.0). Group 10's code in
`group_10_project-main/` stays under its own MIT license.
