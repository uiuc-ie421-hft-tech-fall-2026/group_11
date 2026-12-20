---
phase: 11-database-api
plan: 01
status: complete
completed: 2026-12-17
---

# Plan 11-01 Summary

`adsbt api serve` answers the globe from the database: `docs/api.md`. On the two-antenna recording
with about 100 aircraft in the air, trails for 5 minutes take about 0.5 s and one aircraft's details
about 0.7 s.

## Decisions

- FastAPI and Uvicorn (Python, as the team decided), behind `web/server.js` so the page keeps one
  address. Read-only sessions instead of a separate database role: no role setup per machine.
- `until` defaults to the newest stored reception, not the clock, so recordings loaded long ago
  work the same as live data (and the event-time rule holds for the queries).
- Registration and type go in a new `aircraft_registry` table (migration 004), not in `aircraft`:
  that table means "heard by us", and tar1090-db lists about 650,000 aircraft.
- `queries.aircraft_track` never had a speed: ADS-B sends position and velocity in different
  messages, and it joined them on one message. Now the nearest velocity message within 5 s.
- Times as seconds since 1970; unknown values left out; coordinates to 6 decimals (a first version
  rounded every number to 2, which moved positions by up to about 1 km: found on the real data).

## Found on the way

- `test_live_postgres_loader_dedup_and_queries` emptied, and `test_live_postgres_migration`
  migrated, the database ADSB_TEST_DSN names, which the README gives as the real one. Run during
  the soak test it wiped the soak's data. Both now make their own database (Phase 6 branch).
