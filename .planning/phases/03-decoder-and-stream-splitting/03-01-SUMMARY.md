---
phase: 03-decoder-and-stream-splitting
plan: 01
status: complete
completed: 2026-12-11
---

# Plan 03-01 Summary

Built `backend/src/adsb_trust/pipeline/` (config, commands, run, cli), `adsbt pipeline plan|up`,
`configs/pipeline.toml`, `scripts/build-decoders.sh`, `scripts/fetch-aircraft-db.sh`,
`docs/pipeline.md`, 27 new tests. CI builds the decoders and runs the end-to-end tests.

## Measured (2026-12-11, synthetic IQ, readsb 5a43f40, dump1090-fa 465e063, mbuffer R20230301)

- readsb: 436/436 bursts out on the Beast port (1 s of IQ, as fast as possible and real time).
- dump1090-fa: 384/436 (as fast as possible) and 395/436 (real time).
- Two decoders merged: 831 Beast frames (both copies); aircraft.json has one record per
  aircraft, with `t` = F70 / B77W from the database fixture.
- Saved IQ is byte-identical to the input (same sha256), so it replays to the same frames.
- One mbuffer with two outputs: stalled disk stopped the decoder side after 96 KB of 8 MB.
  Split + record mbuffers: decoder side got all 8 MB at once (test).
- Core tests: 167 passed, 98% coverage.

## Requirement status

| Req | Status |
|-----|--------|
| DEC-01 pinned readsb build in CI; Beast/SBS/aircraft.json | Done |
| DEC-02 decoder by config; dump1090-fa alternative | Done |
| DEC-03 known-answer test through the decoder in CI | Done |
| DEC-04 `--db-file` gives registration and type | Done (database fetched by script, not committed) |
| SPLIT-01 one stream to recorder and decoder; slow disk does not stall decoder | Done (two mbuffers, tested) |
| SPLIT-02 saved IQ replays to the same messages | Done (byte-identical) |
| SPLIT-03 two decoders merged | Done, with a change of meaning: aircraft.json is de-duplicated, the Beast stream is not (the database stores each frame once) |

## Deviations

- SPLIT-01 needed two mbuffers rather than one (see 03-CONTEXT D-04).
- Live Pluto+ through the pipeline is still untested on hardware (Phase 2 IQ-03).
