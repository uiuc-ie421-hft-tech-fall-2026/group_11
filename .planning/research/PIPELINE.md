# Research: IQ → decoder → globe → database

**Written:** 2026-12-10, for the refocused roadmap (Phases 2-6).
**Based on:** the IQ revision of the old Phase 5 research (project files, `phase5-iq-draft/05-RESEARCH.md`,
sections 9-11, including a measured spike), the Group 5 code assessment of 2026-12-10, and new
checks for splitting and the database. Sources are listed at the end as [P1]...; "measured" means we
ran it, "checked" means we read the source page on the date given, and "our judgment" is not sourced.

## 1. What IQ is, and what an ADS-B message looks like in it

- An SDR digitizes the radio band around a centre frequency into pairs of numbers, I and Q, for
  each instant. A file of IQ is the raw radio signal before any decoding.
- ADS-B (1090 MHz Extended Squitter) is pulse-position modulation at 1 Mbit/s: an 8 µs preamble
  with pulses at 0, 1.0, 3.5 and 4.5 µs, then 112 bits of 1 µs, where a 1 is a pulse in the first
  half of the bit and a 0 in the second half. A decoder looks at the signal magnitude for preamble
  shapes, slices the bits and checks the 24-bit CRC [P1].

## 2. The professor's radios and the formats we may receive

- ADALM-PLUTO: Xilinx Zynq-7010 (ARM + FPGA) and an AD9363 transceiver with 12-bit ADCs; its tuning
  range covers 1090 MHz [P2][P3]. "Pluto+" is a third-party compatible board (Zynq-7010, AD9363,
  2 RX / 2 TX, Gigabit Ethernet) [P4]; confirm the exact board with the professor.
- Network streaming uses Analog Devices' `iiod` server on TCP port 30431, read with libiio, for
  example `iio_readdev -u ip:HOST -b BUFFER cf-ad9361-lpc voltage0 voltage1`, which writes
  interleaved samples to stdout [P5][P6].
- Samples are 12-bit signed values in 16-bit containers. Whether they are LSB-aligned (readsb's
  `SC16Q11`) or MSB-aligned (`SC16`) must be checked on the real board (`iio_attr ... voltage0`);
  it only changes a scale factor, but file and live must match [P5].
- Data rate at 2.4 MS/s: 2.4e6 × 4 bytes = 9.6 MB/s (about 77 Mbit/s). The professor's 13-minute
  recording is therefore about 7.5 GB as int16, or about 15 GB as complex float32 (arithmetic).
- Formats we may be handed, and what each needs: raw int16 from `iio_readdev` (none, if 2.4 MS/s
  at 1090 MHz); complex float32 from a GNU Radio file sink [P7] (scale and convert); SigMF, whose
  metadata gives datatype, rate and frequency [P8]; MATLAB `.mat` or `.bb` from
  `comm.SDRRxPluto` [P9] (the professor works in MATLAB, so plausible); 8-bit unsigned (readsb reads
  `UC8` directly). If the rate is not 2.4 MS/s, resample before the decoder (section 3).

## 3. Which decoder

| Program | IQ input | Rate | Pluto | Output | License |
|---|---|---|---|---|---|
| **readsb** (wiedehopf fork, 3.16.22, commit 5a43f40; still the HEAD on 2026-12-10) | `--device-type ifile --ifile PATH` or `-` for stdin, `--iformat UC8, SC16, SC16Q11` [P10][P11] | fixed 2.4 MS/s [P10] | built-in driver with `make PLUTOSDR=yes` [P10] | Beast 30005, SBS 30003, raw 30002, `--write-json DIR` (aircraft.json), `--db-file` aircraft database [P10][P11] | GPL-3.0-or-later |
| dump1090-fa (FlightAware) | `--ifile`, `--iformat UC8, SC16, SC16Q11` [P12] | 2.4 MS/s demodulator [P13] | SoapySDR route only | same ports; aircraft.json without type | GPL-2.0-or-later |
| "readsb-dsp" | named by the professor | | | | We found no project by this name (web search 2026-12-10). Ask him for the link. |

Recommendation (our judgment, unchanged from the earlier research): **readsb first.** It is
maintained, reads stdin (so a replayed and a live source look the same to it), has a Pluto driver
as a fallback, writes aircraft.json with aircraft type (Group 5's globe picks 3D models by type),
and speaks the Beast format Phase 1 already parses. Ubuntu 24.04 has no readsb package, so CI builds
it from source (needs `libzstd-dev`, `zlib1g-dev`, `libncurses-dev`; no SDR libraries for file input).

## 4. Spike: synthetic IQ → readsb → Beast → our reader (measured 2026-12-10)

- Generated 2 s of synthetic IQ at 2.4 MS/s (2669 bursts of four textbook frames [P1], 12-bit
  amplitude about 600, noise σ = 15, 20 kHz carrier offset) as `SC16Q11`.
- `readsb --device-type ifile --ifile test.sc16q11 --iformat SC16Q11 --raw` decoded **2669 of 2669**.
- A paced replay through a pipe (`replay | readsb --ifile - ...`) took 2.0 s of wall time for 2.0 s
  of samples. A client using Phase 1's `BeastReader` got the right payloads, signal bytes 46-48
  (about -15 dBFS) and 12 MHz MLAT timestamps that matched sample time.
- readsb exits when its input ends, so looping a file means restarting it (or looping in the replayer).
- Not measured: a real Pluto+ over the network, and the professor's file.
- Scripts: `/mnt/project-files/phase5-iq-draft/spike/` (project files; throwaway, Phase 2 rebuilds
  them with tests).

## 5. Splitting the stream (professor: pipes, FIFOs, mbuffer)

- **`tee`** copies stdin to files and stdout; simple, but a slow output blocks the whole chain.
- **FIFOs** (`mkfifo`) let separate programs read a stream by file name, so readsb can read
  `--ifile /run/iq.fifo` while another process writes it. A FIFO has a small kernel buffer, so a
  stalled reader stalls the writer.
- **`mbuffer`** (Thomas Maier-Komor, current release 20261024) puts a large memory buffer in a pipe
  (`-m` total size, `-s` block size) and accepts `-o` several times to write the same stream to
  several outputs; `-O host:port` sends it over TCP [P14]. This is the tool to keep a slow disk from
  stalling the decoder: `iq-source | mbuffer -m 1G -o /data/iq/run.sc16 -o - | readsb --ifile - ...`
  (exact flags to be tested in Phase 3; whether one slow `-o` output can still hold back the
  others is the key thing to measure).
  **Measured in Phase 3 (2026-12-11, mbuffer R20230301):** it can. One mbuffer writes its
  outputs in step: with the file output stalled, the stdout output stopped after 96 KB of an
  8 MB stream. Fix used: a small "split" mbuffer feeds the decoder and a FIFO, and a second
  "record" mbuffer (`-i FIFO -m 512M -o file`) holds the disk-side buffer; then the decoder side
  got all 8 MB at once while the disk took nothing. Also: `-f` (needed to write into an existing
  FIFO) applies only to the next `-o`, and `-v 1` silences the "No controlling terminal"
  warning while keeping errors.
- At 9.6 MB/s, a 1 GB buffer covers about 100 s of disk stall (arithmetic).
- **Merging two decoders:** readsb can run with networking only and accept Beast input, either
  listening (`--net-bi-port`) or connecting out (`--net-connector HOST,PORT,beast_in`) [P10]. Two
  decoders on the same IQ can feed one such readsb, which then serves the combined stream on its own
  Beast port. How it de-duplicates the same frame from two inputs must be checked in Phase 3.
  **Checked in Phase 3:** the Beast output carries every copy (436 from readsb + 395 from
  dump1090-fa on the same 1 s of synthetic IQ); aircraft.json is merged per aircraft (readsb's
  tracker skips duplicate positions, `track.c` `duplicate_check`). Frame-level de-duplication is
  left to the database writer, which stores each frame once with one reception row per source.

## 6. The globe: Group 5's Spring 2025 app (assessed locally 2026-12-10)

- IE 421 Spring 2025 "Real-time ADS-B Tracking and Collision Warning System" by Kaan Yigit (lead),
  Jonathan Wang, Maison Wu and Bartu Koksal. Express 5 `server.js` on port 8001 serves `public/`
  and a prebuilt Cesium 1.129 at `/Cesium`; plain script tags, no bundler; the Ion token comes from
  `.env` through `GET /config`. Run: `npm ci`, `node server.js`. Rendered headless in our check.
- No live data: 50 planes are generated in the browser (`atc_collision_tracker.js`). Records already
  use aircraft.json names (`hex`, `flight`, `lat`, `lon`, `alt_baro`, `track`, `gs`, `baro_rate`)
  plus `icaoType` for the model.
- Simplest feed (our judgment): readsb writes aircraft.json every second (`--write-json`,
  `--write-json-every 1`); one new route in `server.js` serves that file; the page polls it once a
  second and maps readsb's `t` (type) to `icaoType`. No WebSocket relay needed for v1.
- Known bugs: the collision panel computes metres but labels them NM; `maxHorizSepNM` is unused; only
  one spoofing rule runs (vertical rate > 10000); the ML path is dead (empty CSV, `app.rotue` typo).
- Licensing: no LICENSE file (package.json says ISC, which is npm's default); some `.glb` models
  come from the Fab marketplace with varying licenses. Matthew approved copying the code with
  credit (2026-12-10). Each model's terms still need checking before it is committed.
- **Outcome (Phase 4, 2026-12-11).** Copied into `web/` (PR #9); all models kept at Matthew's
  request with their origins in `web/MODELS.md`. The feed works as sketched above (poll
  `/data/aircraft.json` once a second; readsb's `t` becomes `icaoType`). Fixed: NM label,
  unused `maxHorizSepNM`, grid pairs across cell edges, unknown types never checked. Not
  changed: `cpa()` skips pairs more than 135 degrees apart (head-on). Details: `web/README.md`.

## 7. Database

**Engine.** PostgreSQL (current release 18.7, November 2026 [P15]). Reasons (our judgment): real
concurrent writers for several receivers, declarative partitioning by time for 24/7 retention
[P16], `bytea` for raw frames, good Python drivers. SQLite would be simpler but has one writer at a
time and no partitioning; it could still serve as a single-file export format later.

**Python side (PyPI, checked 2026-12-10):** psycopg 3.3.10 (driver, `COPY` for fast bulk loads),
Alembic 1.20.1 / SQLAlchemy 2.1.10 (migrations), pytest-postgresql 11.0.0 (tests against a real
server). CI can use a `postgres:18` service container on GitHub Actions.

**What "normalized" means here.** Each fact is stored once in its own table and referenced by key
(Codd's normal forms [P17]). A sketch to decide in Phase 5 (our judgment):

| Table | One row per | Notes |
|-------|-------------|-------|
| `site` | physical location | lat, lon, height |
| `receiver` | SDR (for example one Pluto+) | site, model, serial |
| `antenna` | antenna on a receiver | receiver, label, position offset (multi-antenna) |
| `decoder` | decoder build and options | name, version, commit, options hash |
| `capture_session` | one continuous run | receiver, decoder, source (live or file), start, end |
| `iq_file` | saved raw IQ file | session, path, sha256, format, rate, centre frequency |
| `aircraft` | ICAO 24-bit address | first and last seen; registration and type from readsb's database |
| `aircraft_type` | type designator | description |
| `callsign` | distinct callsign text | |
| `frame` | distinct transmitted message | raw bytes, downlink format, type code, aircraft; see below |
| `reception` | one antenna hearing one frame | frame, antenna, session, time, signal level, MLAT ticks |
| `position`, `velocity`, `identification`, `integrity` | decoded content of a frame | keyed by frame |

The hard design question is how to recognise "the same transmission heard twice". The same bytes
repeat legitimately (an aircraft sends identical velocity messages), so a frame needs its bytes
plus a time window (for example within a few milliseconds across antennas of one site). This needs
a decision with Matthew before the migration is frozen.

**Parallel writes.** readsb serves any number of clients on its Beast port, so the globe (reading
aircraft.json) and the database writer (reading Beast through Phase 1's `wire/beast.py` and
`ingest/beast.py`) are independent consumers. The writer buffers in memory and writes in batches
with `COPY`; if the database is slow, the buffer grows to a limit and then records a gap, and the
globe is never touched.

## 8. Open questions (for the professor unless noted)

1. The recorded IQ file: format, sample rate, centre frequency, how to get the 7.5 GB file to us.
2. Live Pluto+: host, port (iiod 30431?), sample type string, one or two antennas per receiver.
3. "readsb-dsp": which project he meant.
4. His own pipeline code (he offered to send it).
5. (Matthew) Database engine sign-off and the frame/reception design. **Answered 2026-12-10:**
   PostgreSQL; each frame stored once with one reception row per antenna or receiver. Still open:
   the rule for "same transmission" (bytes plus time window).
6. (Matthew) Where the database runs for 24/7 use (lab machine, cloud, a Pi?).

## Sources

- [P1] Junzi Sun, *The 1090 Megahertz Riddle*, 2nd ed., TU Delft OPEN Publishing, 2021, https://mode-s.org/decode/ (signal structure, CRC, example frames).
- [P2] Analog Devices, ADALM-PLUTO, https://www.analog.com/en/resources/evaluation-hardware-and-software/evaluation-boards-kits/adalm-pluto.html (located by web search 2026-12-10).
- [P3] Analog Devices, AD9363, https://www.analog.com/en/products/ad9363.html (located by web search 2026-12-10).
- [P4] SDRstore.eu, "GeekRF One vs PLUTO+", https://www.sdrstore.eu/geekrf-one-vs-pluto-plus/ (checked 2026-12-10; vendor page, MEDIUM).
- [P5] Analog Devices, libiio, https://github.com/analogdevicesinc/libiio (cloned at 019b292 on 2026-12-10: `IIOD_PORT 30431`, sample type strings in `doc/source/theory.md`).
- [P6] libiio-utils 0.25 `iio_readdev --help` (measured on Ubuntu 24.04, 2026-12-10).
- [P7] GNU Radio, File Sink, https://wiki.gnuradio.org/index.php/File_Sink (standard reference).
- [P8] SigMF specification, https://github.com/sigmf/SigMF/blob/main/sigmf-spec.md (standard reference).
- [P9] MathWorks, comm.SDRRxPluto, https://www.mathworks.com/help/comm/plutoradio/ref/plutoreceiver.html (located by web search 2026-12-10).
- [P10] readsb, wiedehopf fork, https://github.com/wiedehopf/readsb (cloned at 5a43f40, built and run 2026-12-10; README options `--net-only`, `--net-connector ...,beast_in`, `--net-bi-port`, `--write-json`, `--db-file`, ifile options, checked 2026-12-10; GPL-3.0).
- [P11] readsb manual page, Debian trixie 3.14.1630, https://dyn.manpages.debian.org/trixie/readsb/readsb.1 (checked 2026-12-10).
- [P12] FlightAware dump1090-fa, https://github.com/flightaware/dump1090 (`net_io.c`, ifile options; see CREDITS.md).
- [P13] dump1090 lineage `demod_2400.c` ("6 samples per 5 symbols"), mirror checked 2026-12-10: https://bierauflauf.unix-ag.uni-kl.de/AFG/dump1090/raw/commit/b260e1341ebe62622079218ddd484462c9e79a7f/demod_2400.c
- [P14] mbuffer(1) manual, Arch Linux package 20261024, https://man.archlinux.org/man/mbuffer.1.en (checked 2026-12-10: "-o can be passed multiple times", `-m`, `-s`, `-O`; author Thomas Maier-Komor).
- [P15] PostgreSQL Global Development Group, "PostgreSQL 18.7, 17.12, 16.16, 15.20, and 14.25 Released", https://www.postgresql.org/about/news/postgresql-187-1712-1616-1520-and-1425-released-3442/ (located by web search 2026-12-10).
- [P16] PostgreSQL documentation, "Table Partitioning", https://www.postgresql.org/docs/current/ddl-partitioning.html (standard reference).
- [P17] E. F. Codd, "Further Normalization of the Data Base Relational Model", IBM Research Report RJ909, 1971 (standard reference for normal forms).
- Group 5's code: local assessment on Matthew's Mac, 2026-12-10 (see `.planning/PROJECT.md`, Context).
- PyPI JSON API (pypi.org/pypi/<package>/json) for psycopg, SQLAlchemy, Alembic, pytest-postgresql, queried 2026-12-10.
