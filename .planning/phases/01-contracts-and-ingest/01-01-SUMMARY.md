---
phase: 01-contracts-and-ingest
plan: 01
status: complete
completed: 2026-12-10
requirements: []
key_files:
  created: [backend/pyproject.toml, backend/uv.lock, backend/src/adsb_trust/cli.py, backend/src/adsb_trust/config.py, configs/receiver.toml, .github/workflows/ci.yml, .gitignore, data/README.md]
  modified: [.claude/CLAUDE.md, .planning/PROJECT.md, .planning/ROADMAP.md, .planning/STATE.md, .planning/research/*.md]
---

# 01-01 Summary: rename, skeleton, CI

- `legacy/` renamed to `group_10_project-main/` with `git mv` (history follows: `git log --follow` reaches "plan init"). Path references updated in PROJECT, ROADMAP, STATE, CLAUDE.md and Phase 1 docs; research files got a one-line note instead of rewrites. Remaining `legacy/` mentions describe the rename itself.
- `backend/` package `adsb_trust` (hatchling, uv, Python 3.12 pinned via `.python-version`), CLI `adsbt`, exact dependency pins, `py.typed` marker (needed so detector authors' mypy sees our types; found by the type-check tests).
- import-linter contracts: plugin_api ↛ ingest/recording/wire/cli; schema ↛ the rest. Both kept.
- CI: ruff, ruff format, mypy (src + strict examples), lint-imports, schema drift check, pytest with coverage gate (90%), slow mypy contract tests.

Deviation: pytest-cov 7.1.0 added (Matthew asked for unit tests everywhere; coverage is reported in CI).
