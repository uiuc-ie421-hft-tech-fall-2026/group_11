---
phase: 06-live-database
plan: 01
status: complete
completed: 2026-12-16
---

# Plan 06-01 Summary

Numbers and rules: `docs/database.md`. The first antenna of the recording now keeps all 464,030
messages (before: 247,809).

## Decisions

- Match window 20 ms, nearest in time, each stored transmission used once per antenna. Replies repeat
  after a few milliseconds, so a longer window would join different transmissions.
- One batch is matched at a time (advisory lock). Simpler than resolving races, and still faster than
  eight antennas need.
- Live times come from the decoder's counter, not from when the bytes arrived: frames that arrive
  together would otherwise share one time.
- Schema change in a new migration. Days that already hold data stay daily; only empty ones are
  replaced.
- Each writer has its own spool folder. With a shared one, a writer could load another antenna's
  batches as its own.

## Left

One-hour soak test, status page, the professor's view on the message type split.
