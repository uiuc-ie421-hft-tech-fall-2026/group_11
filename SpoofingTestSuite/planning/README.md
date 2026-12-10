# Archived spoofing plan (2026-12-10)

These are the planning files from when the project's focus was an ADS-B spoofing test suite. They
were moved here, unchanged, when Matthew refocused the project on the IQ → decoder → globe →
database pipeline (2026-12-10). The live plan is in `/.planning/` at the repository root.

- `PROJECT.md`, `REQUIREMENTS.md`, `ROADMAP.md`, `STATE.md`: copies of the old top-level plan
  (Phases 1-2 done, 3-6 not started).
- `phases/02-spoof-injection-and-answer-key/`: the completed Phase 2 plans, summaries and research
  (its source table must stay in sync with `backend/src/spoof_suite/sources.toml`; a test checks it).
- `research/`: the original project research (stack, features, architecture, pitfalls).

Paths in these files are as they were then: `backend/src/adsb_trust/<module>` for spoofing modules
is now `SpoofingTestSuite/backend/src/spoof_suite/<module>`, `configs/attacks` etc. are under
`SpoofingTestSuite/configs/`, and the `adsbt` commands for synth, inject, suites and mock verdicts
are now `spoofsuite` commands.
