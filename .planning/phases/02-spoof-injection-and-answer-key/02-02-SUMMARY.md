---
phase: 02-spoof-injection-and-answer-key
plan: 02
status: complete
completed: 2026-12-10
key_files:
  created: [backend/src/adsb_trust/sim/{profile,trajectory,cpr,rf,emitter,identity,benign,synth}.py, configs/synth/chicago-{5,10,20,30}min.toml, fixtures/profiles/hesperus_testtxt.profile.json, docs/simulator.md]
---

# 02-02 Summary: traffic model and `adsbt synth`

- Field profile measured from Group 10's test.txt (`adsbt profile`): joint identity counts, per-kind presence patterns, decimals (incl. `t`), snapshot freshness, kinematics, callsign shapes, RSSI marginal and path-loss fit.
- Simulator: trajectories on a 1 s grid, CPR quantization (own encoder, pyModeS decode), path-loss RSSI, per-kind broadcast schedule, presence patterns drawn once per aircraft, ten benign event types (hard negatives).
- Receiver default 41.62 N, 87.99 W (estimated, test.txt centroid); airports KORD/KMDW/KRFD/KCMI from FAA NASR.
