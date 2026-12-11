# Conventions

## Cite everything (Matthew, 2026-12-10)

Every algorithm, format, library choice, data set and external fact has a source, and work
reused from previous class groups is credited by name.

1. **Previous groups first.** Anything taken from an earlier class group (code, data, UI,
   protocol, ideas) names the group, the project, and the people, in `CREDITS.md` and next
   to the use (module docstring, doc section or fixture README). Current cases: Group 5's
   globe (IE 421 Spring 2025; Kaan Yigit, Jonathan Wang, Maison Wu, Bartu Koksal), whose copied
   or derived files each carry a header naming Group 5 and the original file, and whose 3D
   models each have an origin and license entry; and Group 10's Hesperus
   (`test.txt` in `fixtures/hesperus/`, MIT, (c) 2025 Derek Warner; team Derek Warner, Vani Ramesh,
   Sirihaasa Nallamothu, Swetha Yegappan).
2. **Code.** A module that implements a published format, algorithm or method has a
   `Sources:` section in its docstring with author/title/URL (or repository and file). Tests
   check this for `ingest/` and `wire/`.
3. **External programs** (decoders, SDR tools, database): name the project, version or
   commit, license and URL in `CREDITS.md` and in the script or config that runs them.
   (Spoofing-detection methods, now parked, follow `SpoofingTestSuite/planning/`: a citation
   block per method config.)
4. **Docs and planning files.** External facts carry a source and the date it was checked;
   say when something is our own judgment rather than sourced.
5. **Data.** Every recording's manifest names its source file and sha256; fixture READMEs
   say where the data came from and whether it is real or hand-made.
6. **Libraries.** New dependencies are added to `CREDITS.md` with license and purpose.

## Code

- Python 3.12, `backend/` package `adsb_trust`, CLI `adsbt` (parked spoofing suite:
  `SpoofingTestSuite/backend/`, package `spoof_suite`, CLI `spoofsuite`). Run `uv run ruff check .`,
  `uv run ruff format .`, `uv run mypy src`, `uv run lint-imports`, `uv run pytest` before pushing.
- Unit tests for every component; CI enforces at least 90% line coverage.
- Event time only: no wall clock inside converters, loaders or manifests; same input gives
  byte-identical output. (The IQ replayer paces itself by the wall clock on purpose; its
  output bytes still do not depend on it.)
- Unknown values are omitted, never written as zero.
- Made-up test data must not look like real data: synthetic aircraft use callsigns starting
  `SYN` and ICAO addresses checked to be absent from the aircraft database (`DE0001`-`DE0006`;
  our first choice, `A0A001`-`A0A006`, belonged to registered aircraft), and files are flagged
  synthetic in their manifest.
- Tests that need outside programs (readsb, dump1090-fa, mbuffer, Node, Chromium) skip locally
  when they are missing; CI installs them, so they always run there.
