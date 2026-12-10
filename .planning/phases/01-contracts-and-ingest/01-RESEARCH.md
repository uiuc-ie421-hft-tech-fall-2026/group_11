# Phase 1: Contracts and Ingest - Research

**Researched:** 2026-12-10
**Domain:** ADS-B data formats (aircraft.json, SBS, Beast), canonical event schema, Python plugin contracts
**Confidence:** HIGH for formats and library APIs (checked locally today); MEDIUM for contract shape (design judgment)

## Summary

Most of what Phase 1 needs was already researched project-wide (`research/STACK.md`, `ARCHITECTURE.md`, `PITFALLS.md`). This file adds what was checked specifically for this phase: the real structure and timing of `test.txt`, what pyModeS 3.7.0 actually returns, and how to generate JSON Schemas from the hot-path dataclasses without duplicating types.

**Primary recommendation:** Build the canonical `Observation` dataclass first, generate its JSON Schema from it, and write the three converters as small pure functions (`bytes/lines in → Observation iterator out`) with fixture-based tests. Freeze the plugin and verdict contracts in the same phase so Phases 2, 3 and 5 can proceed in parallel.

**In plain words:** ADS-B data comes in three flavors. aircraft.json is a "photo" of every plane once a second (smoothed, no exact times). SBS is a text log of decoded messages (no signal strength, no integrity fields). Beast is the raw radio messages with signal strength and a precise counter (richest; what we want from the professor). We turn all three into the same simple one-line-per-message format, and we write a label on each file saying what it can and cannot support.

## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| DATA-01 | Convert test.txt, Beast, SBS into canonical per-message JSONL with event timestamps | §test.txt measurements, §pyModeS checks, §Beast/SBS framing |
| DATA-02 | Manifest per recording (source, sha256, receiver location, synthetic flag, counts) | §Manifest and determinism |
| DATA-03 | Sources without timestamps flagged synthetic-time | §test.txt timing |
| PLUG-01 | Versioned plugin Protocol (name, capabilities, update, reset) | §Contract shape, §mypy and Protocols |
| PLUG-02 | Verdict: score, status, coded reasons with evidence; published schema; mock stream | §Schema generation |

## Findings

### 1. `test.txt` measured (HIGH, measured 2026-12-10)

| Fact | Value | What the converter does |
|------|-------|-------------------------|
| Encoding | Each of 1627 lines is a **JSON string** whose content is a JSON object (double-encoded). `json.loads(json.loads(line))` works for every line. | Unwrap twice; fail loudly on any line that is not. |
| Structure | 8 snapshots of ~203 aircraft each, written back to back (boundaries at lines 203, 406, 609, 812, ...; a couple of aircraft appear in only 4 or 7 snapshots). | Snapshot index = how many times this ICAO has been seen so far. |
| Snapshot gap | From `seen` deltas of aircraft whose `messages` counter did not change: snapshot 0→1 = **2.1 s**, every other gap = **1.0 s** (106-123 aircraft per gap agree; spread 1.0-1.1). Whole file ≈ 9.1 s. | Infer gaps with the median `seen` delta of quiet aircraft; fallback 1.0 s. Mark `time.kind = inferred`. |
| `now` field | absent | No absolute origin: `t` starts at 0.0. |
| Positions | 741 records with lat/lon, 93 aircraft | Position line `t = snapshot_t - seen_pos`; drop stale repeats (same computed time). |
| `alt_baro` | 117 records are the string `"ground"` | `on_ground: true`, no altitude. |
| Mixed int/float | `gs`, `rssi`, `seen`, `track`, ... appear as both | Cast to float on input. |
| Non-standard keys | `dlat`, `dlon`, `ELU` (origin unknown, not in dump1090 docs) | Drop; never feed to detectors. |
| `mlat`, `tisb` | empty lists in every record | Ignore in v1; note in manifest that no MLAT/TIS-B traffic exists. |
| `version` | v2 mostly, v0 ~15%, absent 52 | Carry `version`; absent means unknown. |

So `test.txt` is **real traffic over about 9 seconds with inferred time**: `synthetic: false`, `synthetic_time: true`. Capabilities: `position, velocity, identity, rssi, integrity` (no `per_message`, `rssi_per_message`, `raw_frames`, `timestamps`).

### 2. pyModeS 3.7.0 (HIGH, installed and run locally)

- `pyModeS.decode(hex)` returns a dict. Verified keys: position TC 11 → `altitude`, `cpr_format`, `cpr_lat`, `cpr_lon`, `nic_b`, `nuc_p`; velocity TC 19 → `groundspeed`, `track`, `vertical_rate`, `nac_v` (or `airspeed`, `heading` for subtype 3/4); ident TC 4 → `callsign`, `category`. ICAO comes back **uppercase** (`'40621D'`); canonical form is lowercase.
- **The batch form `decode([..], timestamps=[..])` is stateful:** it paired the even/odd example frames and added `latitude`/`longitude` to both. The converter must not use it, or position decoding becomes hidden and frame-order dependent. Use per-frame `decode()` and our own pairing with `pyModeS.position.airborne_position_pair(even_lat, even_lon, odd_lat, odd_lon, *, even_is_newer)`.
- Public helpers available: `airborne_position_pair`, `airborne_position_with_ref`, `surface_position_pair`, `surface_position_with_ref`, `cprNL`, `resolve_surface_ref`; `pyModeS.util.crc_remainder`.
- No Beast or SBS parser and no encoder in the public API (from STACK.md, consistent with what is exported).
- Known-good frames for fixtures (from the pyModeS docs, decoded today): `8D40621D58C382D690C8AC2863A7` + `8D40621D58C386435CC412692AD6` (even/odd pair → 52.2658, 3.9389), `8D485020994409940838175B284F` (velocity), `8D4840D6202CC371C32CE0576098` (callsign KLM1023), `8DA05F219B06B6AF189400CBC33F` (airspeed velocity).

### 3. Beast framing (HIGH, from STACK.md / dump1090-fa `net_io.c`)

- Frame: `0x1A`, type byte (`'1'` Mode A/C 2 bytes, `'2'` short 7 bytes, `'3'` long 14 bytes, `'4'` status), 6-byte MLAT counter, 1 signal byte, payload. Any literal `0x1A` after the type byte is doubled. Heartbeat: dump1090 sends `1A 31 00 00 00 00 00 00 00 00 00`, i.e. a type `'1'` (0x31, Mode A/C) frame whose body is all zeros; skip it.
- Signal byte → `rssi_dbfs = 20*log10(byte/255)`; byte 0 → field omitted. Using `10*log10` is a classic 2x bug; unit test it.
- The parser is a streaming state machine fed arbitrary chunks (TCP will split frames). Fixtures must include (a) frames whose MLAT or signal byte contains `0x1A`, (b) chunks split mid-escape, (c) garbage before the first frame (resync).
- Fixture construction: wrap the known-good hex frames above in Beast framing with chosen MLAT counters (some containing `0x1A`) and signal bytes (one equal to `0x1A`), written by a small test-only Beast *writer*. The Phase 5 feed server will need the same writer, so put it in `adsb_trust/wire/beast.py`, not in tests.

### 4. SBS framing (HIGH, from STACK.md)

- `MSG,<type>,1,1,<ICAO>,1,<gen date>,<gen time>,<log date>,<log time>,<callsign>,<alt>,<gs>,<track>,<lat>,<lon>,<vrate>,<squawk>,<alert>,<emerg>,<spi>,<onground>` CRLF. 22 fields. Types 1 ident, 3 position, 4 velocity, 5-8 surveillance.
- Date/time are local, no zone: require a zone. Fields can be empty; empty means unknown (omit), not zero.
- No RSSI, integrity fields or raw frames. Capabilities: `position, velocity, identity, per_message, timestamps`.
- Fixture: hand-written lines for 3 aircraft over ~20 s (all message types, a blank-field line, a malformed line that must be counted and skipped, a CRLF/LF mix).

### 5. Schema generation (HIGH, run locally)

`pydantic.TypeAdapter(SomeDataclass).json_schema()` works on a `@dataclass(frozen=True, slots=True)` with `Literal` and `float | None` fields. So the hot-path types stay plain dataclasses (fast, mypy-friendly) and the published JSON Schema is generated from them. Validation at file boundaries also uses `TypeAdapter(...).validate_json`. The manifest is a regular pydantic `BaseModel` (it is only read at boundaries).

### 6. Determinism

- No wall clock in outputs. Sort keys and use compact separators when writing JSONL (`json.dumps(obj, separators=(",", ":"), sort_keys=True)`); floats via `repr` round-trip (Python default).
- Write `.gz` with `gzip.GzipFile(..., mtime=0)` and no filename in the header, else the bytes change every run.
- Test: convert the same input twice into two temp dirs; files must be byte-identical.

### 7. Contract shape (MEDIUM, design judgment)

Roadmap wording ("name, required capabilities, update on observation, reset") and ARCHITECTURE.md Pillar 1 (`on_observation`, `on_tick`, `close`) differ. The plan follows the roadmap (smaller surface, easier to freeze): `meta`, `reset(ctx)`, `update(obs, track) -> Verdict | None`. Decay and alert hysteresis go to the shared alert policy (EVAL-08), so `on_tick` is not needed in v1. `TrackView` is passed so dup-ICAO track splitting can arrive later without changing the signature.

mypy checks structural conformance of a class against a `Protocol` only where the class is used as that type, so the "type checker accepts it" success criterion needs an explicit assignment test: `_: type[Detector] = ExampleDetector` in a file mypy checks (plus a negative test file that must fail mypy, run via `mypy` subprocess in pytest and marked `slow`).

### 8. Import rules

import-linter 2.17 (`lint-imports`) supports `forbidden` and `layers` contracts in `pyproject.toml`. Phase 1 contracts: `adsb_trust.plugin_api` may not import `adsb_trust.ingest`, `adsb_trust.recording`, `adsb_trust.cli`; `adsb_trust.schema` imports nothing else from the package. Later phases add `adsb_trust.detectors` forbidden from `ingest`, `recording`, `labels`, `injector`, `evaluator`.

## Standard Stack (this phase)

| Package | Version | Use |
|---------|---------|-----|
| Python | >=3.12 | runtime |
| pyModeS | 3.7.0 | Beast frame decode |
| pydantic | 2.14.4 | manifest model, schema export, boundary validation |
| numpy | 2.5.5 | seeded RNG in `RunContext` |
| typer | 0.29.3 | `adsbt` CLI |
| pytest / hypothesis | 9.2.0 / 6.170.40 | tests, Beast round-trip property tests |
| mypy / ruff | 2.4.1 / 0.17.7 | types and lint |
| import-linter | 2.17 | layer rules |
| hatchling / uv | 1.33.0 / installed | build, lock |

Versions checked with `pip index versions` on 2026-12-10.

## Don't Hand-Roll

| Problem | Use |
|---------|-----|
| Mode S field decoding, CPR math, CRC | pyModeS 3.7.0 `decode`, `position.*`, `util.crc_remainder` |
| JSON Schema | pydantic `TypeAdapter` |
| CLI parsing | Typer |

Hand-rolled on purpose (no usable library): Beast reader/writer, SBS reader, aircraft.json converter, CPR pairing window.

## Common Pitfalls (phase-specific)

1. **Zero-filling unknowns.** `gs: 0` for "unknown" looks like a stopped aircraft. Omit keys instead.
2. **Stale aircraft.json positions emitted as new measurements.** Dedupe by computed position time.
3. **Beast escapes un-escaped only in the payload.** Un-escape the whole body (MLAT + signal + payload).
4. **Using PipeDecoder or batch `decode` with timestamps.** Both hide or pair data.
5. **Time zones in SBS.** Never use the machine's local zone implicitly.
6. **Non-deterministic gzip headers and dict ordering.**
7. **Contract churn.** Freeze `API_VERSION = "1.0.0"`; a schema diff test catches accidental changes.

## Validation Architecture

| Check | How | Requirement |
|-------|-----|-------------|
| test.txt converts | `adsbt convert hesperus-json group_10_project-main/cesium_app/src/test.txt --out fixtures/recordings/hesperus_testtxt` exits 0; counts match (positions ≤ 741, 204 aircraft) | DATA-01 |
| Beast converts | pytest on fixture `.beast` with escapes and split reads; decoded fields equal pyModeS output; positions from pair match 52.2658/3.9389 | DATA-01 |
| SBS converts | pytest on fixture `.sbs`; malformed line counted and skipped; tz applied | DATA-01 |
| Manifest | validates against `manifest.v1.json`; sha256 matches; test.txt has `synthetic_time: true`, `time.kind: inferred` | DATA-02, DATA-03 |
| Determinism | convert twice → byte-identical obs and manifest | DATA-02 |
| Protocol | `mypy --strict` passes on `examples/minimal_detector.py`; fails on a broken example | PLUG-01 |
| Verdict schema | committed schema equals generated; mock stream validates; invalid verdicts (score out of range, score with status `na`, undeclared reason code) rejected | PLUG-02 |
| Layer rules | `lint-imports` passes in CI | (skeleton) |

## Open Questions

1. Beast clock on the professor's receiver (12 MHz vs 1 GHz). Default 12 MHz with a flag; confirm when the capture arrives.
2. Whether the professor's captures are raw `.beast` bytes or another wrapper (readsb `--write-json`, `.bin` with headers). The reader accepts raw Beast bytes; anything else is a small adapter later.

## Sources

- Local run, 2026-12-10: pyModeS 3.7.0 and pydantic 2.14.4 in a Python 3.12 venv (decode outputs above, `TypeAdapter` on a slotted dataclass).
- Local analysis of `test.txt` (snapshot structure, `seen` deltas).
- `pip index versions` for all packages listed.
- `.planning/research/STACK.md`, `ARCHITECTURE.md`, `PITFALLS.md` (project research, same day).
