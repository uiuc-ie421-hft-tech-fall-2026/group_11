# Database API (Phase 11)

The globe reads live aircraft from readsb's `aircraft.json`; everything about the past comes from the
database through this API. It only reads: every request gets its own session with
`default_transaction_read_only`, so it cannot change anything.

```bash
uv run --project backend adsbt db migrate              # adds aircraft_registry (migration 004)
uv run --project backend adsbt db import-aircraft-db   # registration and type, about 10 s
uv run --project backend adsbt api serve               # http://127.0.0.1:8002/api/
```

`web/server.js` passes `/api/*` to it (`API_URL`, default `http://127.0.0.1:8002`), so the page
needs one address. Interactive docs: http://127.0.0.1:8002/api/docs.

## Endpoints

Times are seconds since 1970 (UTC). Unknown values are left out. `until` (optional) defaults to the
newest stored reception, so a recording loaded long ago with `adsbt db load` works the same as live
data. Every query is bounded in time, so PostgreSQL reads only the hourly partitions it needs.

| Endpoint | Returns |
|----------|---------|
| `GET /api/range` | `first`, `last`: oldest and newest stored reception (`{}` when empty) |
| `GET /api/trails?minutes=5&step=5&until=` | `trails`: per aircraft, positions `{t, lat, lon, alt_ft, ground}` oldest first, the newest one per `step` seconds |
| `GET /api/aircraft/{icao}?hours=24&until=` | registration, type, model, operator, year; callsigns; `latest` position, velocity, identification, integrity; `antennas` (receptions and mean signal per antenna); `messages` in the window. 404 if never heard |
| `GET /api/track/{icao}?minutes=60&step=0&until=` | `points`: positions with `gs_kt`, `track_deg`, `vrate_fpm` from the same aircraft's nearest velocity message (within 5 s) |
| `GET /api/predict/{icao}?horizon=120&step=5&until=` | where the aircraft is predicted to be every `step` s up to `horizon` s (method `intent`, [docs/prediction.md](prediction.md)): `from` (newest position), `points` (`h`, `t`, `lat`, `lon`, `alt_ft`, and `typical_error_m` at 10, 30, 60, 120 s), `autopilot` (selected altitude as set, selected heading). No `points` and a `reason` when the newest position is over 5 s old or there is no speed from the last 10 s; 404 without positions in the last minute |
| `GET /api/health` | the live writers, as `adsbt db health --json` |

`icao` is 6 hexadecimal digits (422 otherwise). A database that cannot be reached, or one without
the latest migrations, gives 503 with an `error` that says which.

ADS-B sends position and velocity in different messages, so a position row never has a speed of its
own; `/api/track` (and `queries.aircraft_track`, which used to join them on the same message and so
never found one) takes the nearest velocity message instead.

Example (the two-antenna recording replayed on 2026-12-17; abridged to the fields shown):

```bash
curl -s localhost:8002/api/aircraft/a1e6b9 | python3 -m json.tool
```

```json
{
    "icao": "a1e6b9",
    "registration": "N221WN",
    "icao_type": "B737",
    "description": "BOEING 737-700",
    "year": 2005,
    "owner": "SOUTHWEST AIRLINES CO",
    "callsigns": [{"callsign": "SWA776", "first_seen": 1797554334.596, "last_seen": 1797555803.213}],
    "latest": {"position": {"t": 1797555806.757, "lat": 41.788396, "lon": -87.744258, "ground": true}},
    "antennas": [
        {"site": "ohare", "receiver": "pluto1", "antenna": "rx1", "receptions": 2519,
         "avg_rssi_dbfs": -13.43, "last_t": 1797555806.757},
        {"site": "ohare", "receiver": "pluto1", "antenna": "rx2", "receptions": 4492,
         "avg_rssi_dbfs": -12.91, "last_t": 1797555796.106}
    ],
    "messages": 4740
}
```

## Speed

On a laptop with about 100 aircraft in the air and both antennas writing: `/api/trails` for 5
minutes about 0.5 s, `/api/aircraft/{icao}` about 0.7 s. The globe asks for trails every 5 s and for
an aircraft only while its panel is open.

## Aircraft registry

`aircraft_registry` holds tar1090-db (the file readsb's `--db-file` uses; `scripts/fetch-aircraft-db.sh`),
about 650,000 aircraft, replaced as a whole on every import. It is separate from `aircraft`, which
lists the aircraft we have heard. Missing types are added to `aircraft_types` with the most common
description as the model. The file states no license, so it is not committed.
