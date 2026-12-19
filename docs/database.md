# Normalized PostgreSQL Database (Phases 5 and 6)

The database stores decoded ADS-B traffic in a normalized PostgreSQL 16 schema:

- **Each static or slow-changing entity is stored once** (`sites`, `receivers`, `antennas`, `decoders`, `aircraft_types`, `aircraft`, `callsigns`, `capture_sessions`, `iq_files`).
- **Each transmitted frame is stored once** in `messages`, even if multiple antennas or decoders (`readsb` + `dump1090-fa`) heard it.
- **Each reception** by an antenna and decoder gets its own row in `receptions` with its arrival time and signal strength (`rssi_dbfs`).
- **Each message type has its own table** next to `messages`.
- **High-volume event tables** are range-partitioned by UTC hour on `t`, so indexes stay small and old data can be dropped cleanly. Hours, separate tables per message type and the staged `COPY` with joins are what Professor Lariviere asked for (Discord, December 2026).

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
    capture_sessions ||--o| writer_status : reports
    antennas ||--o{ feed_gaps : missed

    messages ||--o| positions : has
    messages ||--o| velocities : has
    messages ||--o| identifications : has
    callsigns ||--o{ identifications : references
    messages ||--o| integrities : has
    messages ||--o| altitude_replies : has
    messages ||--o| identity_replies : has
    messages ||--o| all_call_replies : has
    messages ||--o| emergency_statuses : has
    messages ||--o| target_states : has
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
| `writer_status` | One row per live writer run, refreshed about once a second: feed up, `covered_until`, counts, queue, spool, errors. |
| `aircraft_registry` | Registration, type, description, year and operator of about 650,000 aircraft from tar1090-db (`adsbt db import-aircraft-db`); reference data, apart from `aircraft`. |
| `feed_gaps` | A span in which one antenna and decoder's frames were not received (`gap_start`, `gap_end`, `reason`: `feed` or `writer`). |

### Partitioned Event Tables (Hourly on `t`)

| Table | Purpose |
|-------|---------|
| `messages` | One row per transmission (`t`, `icao`, `df`, `tc`, `kind`, `crc_ok`, `raw_bytes`, `dedup_key`). |
| `receptions` | One row per `(message, antenna, decoder)` reception (`t_recv`, `rssi_dbfs`). |
| `positions` | Airborne/surface position fields (`lat`, `lon`, `alt_baro_ft`, `alt_geom_ft`, `on_ground`, CPR fields). |
| `velocities` | Velocity fields (`gs_kt`, `track_deg`, `vrate_fpm`). |
| `identifications` | Identity fields (`callsign_id`, `squawk`, `category`). |
| `integrities` | ADS-B accuracy/integrity indicators (`nic`, `nac_p`, `nac_v`, `sil`, `version`), mostly from operational status messages (type code 31). |
| `altitude_replies` | Altitude sent when a radar or another aircraft asks (DF 0, 4, 16, 20). |
| `identity_replies` | Squawk code sent when a radar asks (DF 5, 21). |
| `all_call_replies` | "I am here": address and capability only (DF 11). |
| `emergency_statuses` | Emergency state and squawk (type code 28). |
| `target_states` | What the autopilot is set to: altitude, its source, heading (type code 29). |

The checksum of the DF 0, 4, 5, 16, 20 and 21 replies is mixed with the aircraft's address, so it
cannot be checked on its own (`crc_ok` is false for them). Treat their values as less certain.

## Same Transmission or a New One?

Aircraft often send the same bytes again: in our recording, 47% of one antenna's messages repeat
another from the last second, some after a few milliseconds. So:

- Every message an antenna hears is kept, repeats included.
- Two receptions are one transmission only if they come from **different** antennas (or decoders),
  have the same bytes, and lie within 20 ms. Each is paired with the nearest in time.
- Loading the same file again adds nothing: those reception times are already stored.

For this the antennas' times must agree to well under a few milliseconds. Antennas of one receiver
share a clock. Live writers take each message's time from the decoder's counter, tied to the
computer's clock, so writers on **different computers need NTP or better**. Measured with eight
antennas and 60,000 messages: no message doubled on a shared clock, 3% extra rows with clocks up to
2 ms apart, 9% with 5 ms. Nothing is lost in either case; a missed match is stored as two
transmissions.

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

Loading creates the hours it needs, and the live writer makes them two hours ahead. To create more, or drop old ones:

```bash
uv run --project backend adsbt db ensure-partitions --hours 48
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
uv run --project backend adsbt db write --beast 127.0.0.1:30005 --receiver r1 --antenna ant1 --surface-ref KORD
```

`--surface-ref` (also on `db load --beast`) is the airport, or any `LAT,LON` within 45 NM. Without it,
aircraft on the ground are stored without a position, because their messages carry only part of it.

### Several Antennas

Run one writer per antenna, each with its own `--antenna` name and its decoder's port. If the
database is down, each writer keeps its batches in its own folder under `data/db-spool` and loads
them afterwards. Writers match messages one batch at a time (an advisory lock), and a batch that
PostgreSQL cancels because of a deadlock is tried again.

Speed on a laptop (PostgreSQL 17, batches of 500): about 16,000 messages/s from one antenna, and
27,000-30,000 messages/s in total from four or eight. Eight antennas at 2,000 messages/s need 16,000.
The recording's 798,533 receptions take 436 MB, about 550 bytes each, so eight antennas at
2,000 messages/s would fill roughly 750 GB a day. Choose `--keep-days` to suit the disk.

### Restarts, Gaps and Health

Restarting or killing a writer, readsb or PostgreSQL loses nothing that is stored, and stores
nothing twice:

- **Database down:** batches go to the writer's spool folder and are loaded when it is back. The
  globe is not affected; it reads readsb, not the database.
- **Writer stopped** (Ctrl-C or `kill`): it stores what it holds, or spools it if that takes longer
  than 30 s. Killed with `kill -9`, what it held in memory (under a second) is lost, and counted in
  the gap below.
- **Spool loaded twice** (a writer killed between storing a batch and deleting its file): loading
  the same reception again adds nothing.
- **readsb restarted:** the writer reconnects with a new Beast decoder, because readsb's counter
  starts again.

What was missed is in `feed_gaps`. Each writer knows up to when everything it received is stored or
spooled (`writer_status.covered_until`). A gap runs from there until the feed is back: when the
connection to readsb was lost (`feed`), and when a writer starts, from where the last run of the
same antenna and decoder got to (`writer`). A quiet sky is not a gap: the writer stays connected.
Times are to within about a second (how often `covered_until` is saved).

```bash
uv run --project backend adsbt db health --json-dir data/live/json            # once
uv run --project backend adsbt db health --json-dir data/live/json --watch 2  # refresh until Ctrl-C
```

```
receiver/antenna       decoder      state    feed    msg/s  lag s queue spool errors     gaps 24h
pluto1/rx1             readsb       running  up      501.9    1.5     0     0      0  1 (128.7 s)
pluto1/rx2             readsb       running  up      338.2    0.6     0     0      0  1 (190.9 s)
readsb, last minute: processed=143982592, dropped=0, lost=0
```

(The recording on 2026-12-17; the gaps are the minutes between two runs, when no writer ran.)
`state` is `running`, `stopped`, or `silent` (no status for 5 s: killed, or cut off from the
database). `lag` is how far `covered_until` is behind. `--json` prints the same as JSON; readsb's
samples come from its `stats.json`.

### Soak Test

`scripts/soak.sh [SECONDS] [OUT_DIR]` runs both antennas of the recording with two writers (an hour
by default), samples each writer's memory and `db health` every minute, and checks for receptions
stored twice. With `FAULTS=1` it also stops PostgreSQL for a minute, kills one writer with `kill -9`
and restarts one readsb. rx2 has to be unpacked first (`configs/recording-source-rx2.toml`).

### Reading It Back

The globe's trails and click panel read the database through a read-only API (`adsbt api serve`):
[`docs/api.md`](api.md).

Example analytical queries (`aircraft_per_hour_per_antenna`, `aircraft_track`, `receiver_message_stats`) live in `adsb_trust.db.queries`.
