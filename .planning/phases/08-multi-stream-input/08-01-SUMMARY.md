---
phase: 08-multi-stream-input
plan: 01
status: complete
completed: 2026-12-16
---

# Plan 08-01 Summary

Any number of streams are read in step from files, archives or TCP. The two-channel Pluto+ command
is built but has not been run on hardware.

## Decisions

- Streams reuse `adsbt iq source`, so going live is a change in the source file only.
- Streams in different `sync_group`s are refused for now: without a common clock and oscillator
  their phase cannot be compared.
- An archive is read as a stream and never unpacked. Each member opens the archive again, so
  starting on the second file of a large archive takes a while.
