---
phase: 09-calibration-solver
plan: 01
status: complete
completed: 2026-12-15
---

# Plan 09-01 Summary

On simulated captures the true antenna positions fall within the reported error bars. No real
capture has been tried.

## Decisions

- **All antennas are solved together.** Solving each alone left errors of tens of metres, because
  reported aircraft positions are metres off. All antennas hear the same aircraft, so a joint
  solution can correct those positions.
- **Height is an input.** Parked aircraft are all at one height; the data does not determine an
  antenna's height. Missing height marks the answer weak.
- **Only DF17 and DF11**, the aircraft's own transmissions. DF18 may be relayed from the ground.
- **Only parked aircraft position the antennas**; flying aircraft help line up the clocks.
- Failures are per antenna and come with a reason.

## Limits

- Error bars assume unrelated errors between aircraft and the same timing behaviour for every
  message. A receiver whose timing depends on signal strength would break that.
- Other positions that fit are searched for from a grid of starting points out to 15 km.
