# Phase 3: Decoder and Stream Splitting - Context

**Gathered:** 2026-12-11
**Status:** Complete (PR #8, merged 2026-12-11)
**Requirements:** DEC-01, DEC-02, DEC-03, DEC-04, SPLIT-01, SPLIT-02, SPLIT-03

## Goal

An off-the-shelf decoder turns the IQ stream from Phase 2 into aircraft messages, and the raw IQ
is saved to disk at the same time without slowing the decoder. In plain words: plug in readsb,
and keep a copy of the raw samples while it runs.

## Decisions (Claude's defaults; Matthew can veto)

- **D-01 Decoders are separate programs, started by `adsbt pipeline up`** with plain OS pipes
  and FIFOs, exactly like the shell form `adsbt pipeline plan` prints. Nothing is linked into
  our code (readsb is GPL-3.0, dump1090-fa GPL-2.0+), and anyone can run the same thing by hand.
- **D-02 Pinned builds:** `scripts/build-decoders.sh` builds readsb at wiedehopf 5a43f40
  (3.16.22) and dump1090-fa at FlightAware 465e063, with no SDR drivers (input is always a
  stream). CI runs the same script, cached on the script's hash. Build takes about 10 s.
- **D-03 Ports are explicit and bound to 127.0.0.1 by default** (`--net-bind-address`);
  `[output] host = "0.0.0.0"` opens them to the network. readsb opens no ports unless told, and
  dump1090-fa's extra input ports are switched off so two decoders can run side by side.
- **D-04 Two mbuffers when saving raw IQ.** A single mbuffer with two outputs writes them in
  step, so a stalled disk stalls the decoder (measured: decoder side stopped after 96 KB). The
  "split" mbuffer (16 MB) feeds the decoder and a FIFO; the "record" mbuffer (512 MB by default,
  about 53 s at 9.6 MB/s) reads the FIFO and writes the file.
- **D-05 Several decoders:** each reads its own FIFO and serves Beast on an internal port; a
  network-only readsb merges them (`--net-connector ...,beast_in`, delay 1 s) and serves the
  normal outputs and aircraft.json. The Beast stream keeps every copy; de-duplication by frame
  is the database writer's job (store-once design approved by Matthew 2026-12-10).
- **D-06 Start consumers first.** Decoders, merger and recorder start and their ports open
  before the source starts, and the runner holds each FIFO open so no reader sees end-of-file
  early. A client connected at "ready" sees every message. Stop goes source first.
- **D-07 Captured IQ gets a manifest** (`origin.kind = "captured"`, format, rate and centre
  frequency from the source config) written after the stream ends, so it replays like any
  other recording. Folder name `--name` or `capture-<UTC start time>` (wall clock is fine
  here: it names a live capture; nothing inside the manifest depends on it).
- **D-08 Aircraft database:** `scripts/fetch-aircraft-db.sh` clones tar1090-db (csv branch) into
  `data/aircraft-db/` (not committed: no license stated). Missing file: warning, run without
  types. Test fixture: 42 credited rows (readsb ignores files under 1000 bytes).
- **D-09 Synthetic IQ gets `--lead-in`** (seconds of noise before the first burst, default 1 ms
  as before) so a client can connect before the first message in demos.
- **D-10 Decoders exit with code 1 at end of input** ("Abnormal exit" is how both report end of
  file); the pipeline's exit code is the source's.

## Out of scope here

The globe (Phase 4), the database writer (Phase 6), and resampling IQ that is not 2.4 MS/s
(the pipeline refuses it with a clear message; the professor's file format is still unknown).
