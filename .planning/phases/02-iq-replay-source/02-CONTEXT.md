# Phase 2: IQ Replay Source - Context

**Gathered:** 2026-12-10
**Status:** Complete (PR #7, merged 2026-12-10)
**Requirements:** IQ-01, IQ-02, IQ-03, IQ-04, IQ-05

## Goal

A recorded IQ file can be played into the pipeline exactly as a live SDR would deliver it, and a
live Pluto+ can take its place by changing config. In plain words: the "mock radio".

## Decisions (Claude's defaults; Matthew can veto)

- **D-01 Formats follow readsb.** `sc16q11`, `sc16`, `uc8` with readsb's scaling (`convert.c`
  at 5a43f40), plus `cf32` for GNU Radio captures, which is converted before decoding.
- **D-02 IQ recording = folder** with `samples.<format>` + `manifest.json` (`IqManifest`,
  published as `docs/schema/iq-manifest.v1.json`). SigMF pairs and bare files (with
  `--format`/`--rate`) are also accepted. Unknown centre frequency is omitted, not zero.
- **D-03 Output is a byte stream** on stdout, a FIFO or a file. readsb reads it with
  `--device-type ifile --ifile -`. This is what makes file and live interchangeable.
- **D-04 Pacing against the start time** (`start + n / (rate * speed)`), so no drift; the
  schedule (`timed_chunks`) has no waiting in it, and the blocking replayer and asyncio server
  both use it.
- **D-05 TCP server semantics copy a networked radio / dump1090:** data from the moment of
  connection, slow clients dropped and counted, `--wait-for-client` for demos and tests.
- **D-06 TCP client writes whole samples only** and reconnects with backoff 0.5-8 s.
- **D-07 Live Pluto+ via libiio command-line tools** (`iio_attr` to tune, `iio_readdev` to
  stream) rather than Python bindings: no compiled dependency, same tools the professor's team
  can run by hand. Untested on hardware until he sends connection details; readsb's own Pluto
  driver is the fallback.
- **D-08 Synthetic IQ for tests** (`adsbt iq synth`): textbook frames, exact box-filtered PPM
  envelope, seeded NumPy streams (timing and signal separate), `truth.jsonl` answer key. It
  exercises the signal path, not realistic traffic.
- **D-09 numpy joins the core dependencies** (it was spoofing-only before the refocus).
- **D-10 No MATLAB `.mat` reader yet**: needs the professor's file in hand (and scipy). Added
  when the file arrives if it is in that format.

## Out of scope here

Running readsb as part of the pipeline, building it in CI, and stream splitting with `mbuffer`
are Phase 3.
