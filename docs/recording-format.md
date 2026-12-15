# Recording format (v1)

A **recording** is a folder with two files:

| File | What it is |
|------|------------|
| `obs.jsonl` (or `obs.jsonl.gz`) | One line per observation: one ADS-B message, or one aircraft.json record. |
| `manifest.json` | A label for the whole recording: where it came from, how its times were obtained, and what it can and cannot support. |

Every kind of input (the Hesperus `test.txt`, and the SBS text and Beast binary that decoders
such as readsb and dump1090 serve) is converted into this one shape with `adsbt convert`, so
the database loader (and the parked spoofing suite in `SpoofingTestSuite/`) only ever deal with
one format. The JSON Schemas are in `docs/schema/`
(generated from the code with `adsbt schema export`; CI fails if they drift).

## Observation fields

Unknown values are **left out of the line, never written as 0**. A missing `gs_kt` means
"we don't know the speed", not "the aircraft is stopped".

| Field | Unit / values | Why it exists |
|-------|---------------|---------------|
| `v` | `1` | Format version, so old files are recognised. |
| `id` | 0, 1, 2, ... | Position in the file. Spoof labels (Phase 2) point at these ids. |
| `t` | seconds | **Event time**: when the data was true. Detectors use only this, never the wall clock. See "Time" below. |
| `src` | `ajson` / `sbs` / `beast` / `sim` | Which input format it came from. `sim` means made by our own traffic simulator (Phase 2). Injected spoof messages keep the recording's `src`, so it never gives a label away. |
| `icao` | 6 lowercase hex chars | The aircraft's 24-bit address. A leading `~` marks a non-ICAO (TIS-B) address. |
| `kind` | `position`, `velocity`, `ident`, `status`, `snapshot`, `other` | Which message type produced it. `snapshot` is an aircraft.json record minus its position; `other` keeps every remaining message (needed to see duplicate addresses). |
| `t_recv` | seconds | When our computer received it (live feeds only). |
| `lat`, `lon` | degrees WGS84 | Claimed position. Always both or neither. |
| `alt_baro_ft`, `alt_geom_ft` | feet | Barometric and GNSS altitude. |
| `on_ground` | bool | aircraft.json's `alt_baro: "ground"` becomes `on_ground: true` with no altitude. Beast surface-position messages (type codes 5-8) are `true` as well. |
| `gs_kt`, `track_deg`, `vrate_fpm` | knots, degrees, ft/min | Claimed velocity. |
| `callsign`, `squawk`, `category` | text | Identity. |
| `rssi_dbfs` | dBFS (<= 0) | Received signal strength. Per message from Beast; an 8-message average in aircraft.json; absent in SBS. |
| `nic`, `nac_p`, `nac_v`, `sil`, `version` | integers | Integrity and accuracy the aircraft claims about its own position. Spoofers may forge these, so they are weak evidence. |
| `raw`, `df`, `tc`, `crc_ok` | hex, ints, bool | The raw Mode S message (Beast only), its downlink format and type code, and whether its checksum is valid. |
| `cpr_fmt`, `cpr_lat`, `cpr_lon` | 0/1, ints | Raw compact-position fields (Beast only). A future CPR-consistency detector needs these. |

Lines are written with sorted keys and no spaces, so converting the same input twice gives
byte-identical files. The manifest contains no wall-clock values for the same reason.

## Time

The Hesperus `test.txt` sample was recorded by **Group 10's Hesperus project** (UIUC, Spring
2025; see `CREDITS.md`). Format facts below come from FlightAware dump1090-fa (`net_io.c`,
`README-json.md`, https://github.com/flightaware/dump1090, checked 2026-12-10).


| Source | How `t` is obtained | `time.kind` | `synthetic_time` |
|--------|---------------------|-------------|------------------|
| Hesperus `test.txt` (aircraft.json) | No timestamps exist. The file is 8 snapshots back to back. The gap between snapshots is inferred from aircraft that received no new messages (their `seen` age grows by exactly the gap): measured 2.1 s, then 1.0 s six times, about 9 s in all. Snapshot 0 is `t = 0`. A position is at `snapshot_t - seen_pos`, other fields at `snapshot_t - seen`, so `t` can be negative (an aircraft last heard 290 s earlier). Repeats with the same computed time are stale copies and are written once. | `inferred` | `true` |
| SBS (port 30003) | The "generated" date and time on each line, read in the receiver's time zone (dump1090 writes local time without a zone; set it with `--tz` or `configs/receiver.toml`). | `absolute` | `false` |
| Beast (port 30005) | The 48-bit receiver counter, divided by its clock rate (`--beast-clock`, 12 MHz default; 1 GHz for Radarcape), relative to the first frame. Add `--t0` to anchor it to a real time. | `relative` (or `absolute` with `--t0`) | `false` |

Results computed on `synthetic_time: true` recordings are plumbing tests, not evidence of how
well a detector works.

## Manifest

| Field | Meaning |
|-------|---------|
| `name` | Recording name. |
| `source` | Original file name, format, sha256 and size, so you can prove which input was used. |
| `output` | The obs file name and its sha256. |
| `converter` | Converter name, package version, pyModeS version and options used. |
| `receiver` | Antenna lat/lon/alt and `provenance` (`configured`, `estimated` or `unknown`). Unknown until the professor confirms it; signal-vs-distance detectors then report "not applicable". |
| `synthetic` | `true` if the traffic itself is made up (injector output, hand-made fixtures). `test.txt` is real traffic: `false`. |
| `time` | `kind`, `synthetic_time`, `method` (how times were derived), `origin` (epoch of t=0 if known). |
| `capabilities` | What the data can support (table below). |
| `counts` | Observations, aircraft, positions, by kind, by source, times `t` went backwards, items skipped by reason. |
| `t_min`, `t_max` | Time span. |

## Capabilities

The same names are used by detectors to declare what they need (`DetectorMeta.requires`).

| Capability | Hesperus test.txt | SBS | Beast |
|------------|:---:|:---:|:---:|
| `position` | yes | yes | yes |
| `velocity` | yes | yes | yes |
| `identity` | yes | yes | yes |
| `rssi` | yes (averaged) | no | yes |
| `rssi_per_message` | no | no | yes |
| `integrity` (NIC/NACp/SIL) | yes | no | yes |
| `raw_frames` | no | no | yes |
| `per_message` (duplicate ICAOs visible) | no | yes | yes |
| `timestamps` (measured times) | no | yes | yes |

Beast is the only format that supports every planned detector, which is why it is the format
to ask the professor for.

## Examples

```json
{"alt_baro_ft":2675,"icao":"aa477b","id":382,"kind":"position","lat":41.999496,"lon":-87.954795,"nac_p":10,"nic":8,"rssi_dbfs":-20.2,"sil":3,"src":"ajson","t":-0.1,"v":1,"version":2}
{"alt_baro_ft":5100,"icao":"a6d88b","id":1,"kind":"position","lat":41.9995,"lon":-87.9548,"on_ground":false,"src":"sbs","t":1796157000.5,"v":1}
{"alt_baro_ft":38000,"cpr_fmt":1,"cpr_lat":74158,"cpr_lon":50194,"crc_ok":true,"df":17,"icao":"40621d","id":2,"kind":"position","lat":52.26578,"lon":3.938913,"raw":"8d40621d58c386435cc412692ad6","rssi_dbfs":-6.05,"src":"beast","t":1.0,"tc":11,"v":1}
```

## Commands

```bash
cd backend
uv run adsbt convert hesperus-json ../fixtures/hesperus/test.txt --out ../data/recordings/hesperus
uv run adsbt convert sbs capture.sbs --out ../data/recordings/x [--tz America/Chicago]
uv run adsbt convert beast capture.beast --out ../data/recordings/y [--beast-clock 12e6] [--t0 EPOCH]
```

Aircraft on the ground send a *surface* position, which repeats every 90 degrees of latitude and
longitude, so it needs a point within 45 NM to decode. `convert beast` uses the receiver's location
from `configs/receiver.toml`; if that is not set, give `--surface-ref 41.98,-87.90` or an airport
code (`--surface-ref KORD`). Without either, those lines keep `on_ground`, `gs_kt` and the raw
`cpr_*` fields but have no `lat`/`lon`.

Add `--gzip` for `obs.jsonl.gz`, `--synthetic` for made-up traffic, `--receiver` for another
receiver config.
