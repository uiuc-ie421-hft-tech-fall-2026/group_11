---
phase: 09-measurement
plan: 01
status: complete
completed: 2026-12-16
---

# Plan 09-01 Summary

On the 19.5 minute two-antenna recording, 30 s averages of a stopped aircraft mostly stayed within
1-4 degrees, 0.1-0.7 dB and 2-7 ns. A few aircraft were much worse (up to 12 degrees), so the
detector must compare several aircraft.

## Decisions

- Only the reference stream is decoded; the others are cut at the same samples.
- The decoder starts once samples flow: readsb exits after about 20 s without any.
- Gain is measured after lining the copies up in time. Before that, a time shift looked like a
  gain change.
- The simulator low-passes its bursts, as a radio does. Without it, time drift read 12% low.
