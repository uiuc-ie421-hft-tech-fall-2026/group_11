---
phase: 02-spoof-injection-and-answer-key
plan: 03
status: complete
completed: 2026-12-10
key_files:
  created: [backend/src/adsb_trust/injector/{engine,speed_gate}.py, backend/src/adsb_trust/injector/attacks/{base,ghost,path_shift,drift}.py, configs/attacks/*.toml]
---

# 02-03 Summary: injector engine; ghost, path shift, drift

- `inject(rec, specs, seed, out)`: one seeded stream per attack, keeps legit order, interleaves injected messages by (t, seeded hash), writes recording + `truth/` + `scenario.json`, computes exposure and dump1090 `passes_speed_gate`. `adsbt inject`.
- Attacks register only with `CITATIONS` and `ORIGIN`. Moved positions go back on the CPR grid and every written number uses the host's decimals (`host_round`).
