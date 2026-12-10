---
phase: 02-iq-replay-source
plan: 01
status: complete
completed: 2026-12-10
---

# Plan 02-01 Summary

Built the IQ source: `backend/src/adsb_trust/iq/` (formats, files, inspect, synth, replay, net,
source, cli), `schema/iq.py`, `configs/iq-source.toml`, `docs/iq.md`, 44 new tests.

## Measured

- 60 s file replayed in 60.28 s, including program start-up (IQ-01, 1% target).
- Synthetic 3 s file, 832 bursts: readsb (wiedehopf 3.16.22, 5a43f40) decoded 832/832 through
  `iq replay | readsb` (3.30 s) and through `iq serve` → `iq read | readsb` (3.27 s); 576/576
  for 2 s through a FIFO.
- Core tests: 140 passed (core coverage 99%).

## Requirement status

| Req | Status |
|-----|--------|
| IQ-01 replay at rate or multiple to stdout/FIFO/TCP | Done |
| IQ-02 TCP IQ server like a networked radio | Done |
| IQ-03 live Pluto+ by config | Built and unit-tested (command construction); hardware check waits for the professor's host/port and sample type |
| IQ-04 inspect and convert | Done for sc16q11/sc16/uc8/cf32 and SigMF; MATLAB `.mat` waits for the file (D-10) |
| IQ-05 synthetic known-answer IQ | Done |

## Deviations

- Async tests use `asyncio.run` inside plain tests rather than adding pytest-asyncio.
- `adsbt iq source` for Pluto+ is excluded from coverage (`_run_pluto`, needs hardware).
