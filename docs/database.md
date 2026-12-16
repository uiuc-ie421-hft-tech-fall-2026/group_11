# Normalized PostgreSQL Database (Phase 5)

The database stores decoded ADS-B traffic in a normalized PostgreSQL 16 schema:

- **Each static or slow-changing entity is stored once** (`sites`, `receivers`, `antennas`, `decoders`, `aircraft_types`, `aircraft`, `callsigns`, `capture_sessions`, `iq_files`).
- **Each transmitted frame is stored once** in `messages`, even if multiple antennas or decoders (`readsb` + `dump1090-fa`) heard it.
- **Each reception** by an antenna and decoder gets its own row in `receptions` with its arrival time and signal strength (`rssi_dbfs`).
- **High-volume event tables** (`messages`, `receptions`, `positions`, `velocities`, `identifications`, `integrities`) are range-partitioned by UTC day on `t` so indexes stay small and old days can be dropped cleanly.

## Entity-Relationship Diagram

```mermaid
erDiagram
    sites ||--o{ receivers : hosts
    receivers ||--o{ antennas : has
    receivers ||--o{ capture_sessions : records
    capture_sessions ||--o{ iq_files : produces

    aircraft_types ||--o{ aircraft : classifies
    aircraft ||--o{ callsigns : uses
    aircraft ||--o{ messages : transmits

    messages ||--o{ receptions : heard_by
    antennas ||--o{ receptions : receives
    decoders ||--o{ receptions : decodes
    capture_sessions ||--o{ receptions : during

    messages ||--o| positions : has
    messages ||--o| velocities : has
    messages ||--o| identifications : has
    callsigns ||--o{ identifications : references
    messages ||--o| integrities : has
```

## Tables

### Reference & Session Tables

| Table | Purpose |
|-------|---------|
| `sites` | Physical antenna site location (`lat`, `lon`, `alt_m`, `provenance`). |
| `receivers` | Radio hardware unit at a site (e.g., Pluto+ SDR or file-replay receiver). |
| `antennas` | Individual antenna port connected to a receiver (`azimuth_deg`, `gain_db`). |
| `decoders` | Decoder software and options (`readsb`, `dump1090-fa`, version, options JSON). |
| `capture_sessions` | One recording or live-stream run (`started_at`, `ended_at`, `source_kind`, `synthetic`). |
| `iq_files` | Raw IQ capture metadata (`path`, `sha256`, `format`, `sample_rate_hz`, `size_bytes`). |
| `aircraft_types` | ICAO type designators (`B77W`, `F70`, etc.), manufacturer, model, wake category. |
| `aircraft` | One row per 24-bit ICAO address (`icao`, `registration`, `icao_type`, `first_seen`, `last_seen`). |
| `callsigns` | Callsigns used by an aircraft over time (`icao`, `callsign`, `first_seen`, `last_seen`). |

### Partitioned Event Tables (Daily on `t`)

| Table | Purpose |
|-------|---------|
| `messages` | One row per unique transmitted frame (`t`, `icao`, `df`, `tc`, `kind`, `crc_ok`, `raw_bytes`, `dedup_key`). |
| `receptions` | One row per `(message, antenna, decoder)` reception (`t_recv`, `rssi_dbfs`). |
| `positions` | Airborne/surface position fields (`lat`, `lon`, `alt_baro_ft`, `alt_geom_ft`, `on_ground`, CPR fields). |
| `velocities` | Velocity fields (`gs_kt`, `track_deg`, `vrate_fpm`). |
| `identifications` | Identity fields (`callsign_id`, `squawk`, `category`). |
| `integrities` | ADS-B accuracy/integrity indicators (`nic`, `nac_p`, `nac_v`, `sil`, `version`). |

## Running PostgreSQL and Applying Migrations

Start PostgreSQL 16 locally with Docker Compose:

```bash
docker compose up -d
```

Apply the schema migrations (uses `DATABASE_URL` if set, otherwise `postgresql://adsb:adsb@localhost:5432/adsb`):

```bash
uv run --project backend adsbt db migrate
uv run --project backend adsbt db status
```

Pre-create additional daily partitions ahead of time, or prune expired partitions:

```bash
uv run --project backend adsbt db ensure-partitions --days 14
uv run --project backend adsbt db prune --keep-days 30
```

## Batch Loading & Live Streaming

Load a Phase 1 canonical recording or a raw Beast capture using PostgreSQL `COPY`:

```bash
uv run --project backend adsbt db load data/recordings/sample_beast --receiver r1 --antenna ant1
uv run --project backend adsbt db load fixtures/captures/sample.beast --beast --receiver r1
```

Stream decoded Beast frames live from `readsb` (`127.0.0.1:30005`) into PostgreSQL in parallel with the 3D globe:

```bash
uv run --project backend adsbt db write --beast 127.0.0.1:30005 --receiver r1 --antenna ant1
```

Example analytical queries (`aircraft_per_hour_per_antenna`, `aircraft_track`, `receiver_message_stats`) live in `adsb_trust.db.queries`.
