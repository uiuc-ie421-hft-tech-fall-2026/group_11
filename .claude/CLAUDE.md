## Project

**group-11-adsb-pipeline** (repository name: group-11-adsb-spoofing)

A live ADS-B pipeline built by UIUC Group 11 (IE 421): an IQ source (a recorded file replayed at real speed now, a Pluto+ SDR over TCP later) feeds an off-the-shelf decoder (readsb first, dump1090-fa as the alternative), the decoded aircraft show on Group 5's Spring 2025 Cesium globe in real time, and the same decoded messages are written in parallel to a normalized PostgreSQL database built for 24/7, multi-antenna, multi-receiver use. The database layer is the focus. Spoofing detection was the original focus and is parked in `SpoofingTestSuite/` (own package `spoof_suite`, CLI `spoofsuite`, not in CI; run its tests by hand).

**Core Value:** Raw radio samples from a file or a live SDR become aircraft on the 3D globe in real time, and the same decoded messages land in a normalized database that can run 24/7 across several antennas and receivers.

### Constraints

- **Decoder**: off-the-shelf only (readsb, dump1090-fa). Do not write our own decoder: Group 9 does that.
- **Data source**: replayed IQ files until the professor's live Pluto+ details arrive
- **Legal/safety**: receive only, no RF transmission
- **Scope**: must not overlap Group 9's deliverables (decoder, latency benchmarks, camera fusion, FPGA)
- **Frontend**: Group 5's globe (copied into `web/` with credit, approved by Matthew 2026-12-10), extended rather than rewritten
- **Language**: Python for our code (decision from Matthew)

## Technology Stack

Research and versions for the pipeline: `.planning/research/PIPELINE.md` (readsb, IQ formats, Pluto+, mbuffer, PostgreSQL, psycopg, Group 5's globe). The original stack research (pyModeS 3.7.0 `decode()` only, hand-written Beast/SBS framers, uv + hatchling, pytest, ruff, mypy, pydantic, Typer) still applies to `backend/` and is archived at `SpoofingTestSuite/planning/research/STACK.md`.

Key facts that are easy to get wrong:

- pyModeS 3.x is not backwards compatible with 2.x: use `decode(hex)`; do not use `PipeDecoder` (it hides anomalies) or batch decode with timestamps (it pairs CPR internally).
- Beast escaping: every literal `0x1A` after the type byte is doubled; signal byte to dBFS is `20*log10(byte/255)`; MLAT counter is 12 MHz in readsb/dump1090.
- readsb's demodulator runs at a fixed 2.4 MS/s and reads `UC8`, `SC16` or `SC16Q11` from a file or stdin (`--device-type ifile --ifile -`).
- One `mbuffer` with several `-o` outputs writes them in step (a stalled disk stalls the decoder); the pipeline uses a split mbuffer plus a separate record mbuffer. `-f` applies only to the next `-o`. Decoders are built by `scripts/build-decoders.sh` (pinned commits) into `.tools/bin`.
- Python >= 3.12, uv with a committed `uv.lock` (one per package: `backend/`, `SpoofingTestSuite/backend/`).

## Conventions

Full text: `.planning/CONVENTIONS.md`.

- **Cite everything (Matthew, 2026-12-10).** Every algorithm, format, library choice, data set and external fact has a source. Work reused from previous class groups is credited by name in `CREDITS.md` and next to where it is used: Group 5 (Kaan Yigit, Jonathan Wang, Maison Wu, Bartu Koksal) supplies the target globe; Group 10's Hesperus (only `test.txt` kept, in `fixtures/hesperus/`, MIT, (c) 2025 Derek Warner; team Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan) supplies `test.txt`. Modules implementing a published format or method carry a `Sources:` docstring section. New dependencies go in `CREDITS.md`.
- Unit tests for every component; CI enforces >= 90% coverage.
- Event time only, no wall clock in detectors/converters/manifests; reruns are byte-identical.
- Unknown values are omitted, never zero-filled.
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->

## Architecture

Architecture not yet mapped. Follow existing patterns found in the codebase.
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->

## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, `.github/skills/`, or `.codex/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->

## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:

- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->

<!-- GSD:profile-start -->

## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
