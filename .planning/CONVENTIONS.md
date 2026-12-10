# Conventions

## Cite everything (Matthew, 2026-12-10)

Every algorithm, format, library choice, data set and external fact has a source, and work
reused from previous class groups is credited by name.

1. **Previous groups first.** Anything taken from an earlier class group (code, data, UI,
   protocol, ideas) names the group, the project, and the people, in `CREDITS.md` and next
   to the use (module docstring, doc section or fixture README). Group 10's Hesperus
   (`group_10_project-main/`, MIT, (c) 2025 Derek Warner; team Derek Warner, Vani Ramesh,
   Sirihaasa Nallamothu, Swetha Yegappan) is the current case.
2. **Code.** A module that implements a published format, algorithm or method has a
   `Sources:` section in its docstring with author/title/URL (or repository and file). Tests
   check this for `ingest/` and `wire/`.
3. **Detection methods** (Phase 4+): each method config has a citation block (authors,
   title, venue, year, URL), the paper's reported results, and every adaptation we made.
4. **Docs and planning files.** External facts carry a source and the date it was checked;
   say when something is our own judgment rather than sourced.
5. **Data.** Every recording's manifest names its source file and sha256; fixture READMEs
   say where the data came from and whether it is real or hand-made.
6. **Libraries.** New dependencies are added to `CREDITS.md` with license and purpose.

## Code

- Python 3.12, `backend/` package `adsb_trust`, CLI `adsbt`. Run `uv run ruff check .`,
  `uv run ruff format .`, `uv run mypy src`, `uv run lint-imports`, `uv run pytest` before pushing.
- Unit tests for every component; CI enforces at least 90% line coverage.
- Event time only: no wall clock inside detectors, converters or manifests; same input gives
  byte-identical output.
- Unknown values are omitted, never written as zero.
