-- 001_initial.sql: Normalized PostgreSQL schema for Group 11 ADS-B pipeline (DB-01, DB-02, OPS-03).
-- Reference entities are stored once; high-volume message & reception tables are partitioned by day.

CREATE TABLE IF NOT EXISTS sites (
    site_id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    alt_m DOUBLE PRECISION,
    provenance TEXT NOT NULL DEFAULT 'unknown'
        CHECK (provenance IN ('unknown', 'configured', 'estimated')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS receivers (
    receiver_id BIGSERIAL PRIMARY KEY,
    site_id BIGINT REFERENCES sites(site_id) ON DELETE RESTRICT,
    name TEXT NOT NULL UNIQUE,
    hardware TEXT,
    sample_rate_hz DOUBLE PRECISION,
    center_freq_hz DOUBLE PRECISION,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS antennas (
    antenna_id BIGSERIAL PRIMARY KEY,
    receiver_id BIGINT NOT NULL REFERENCES receivers(receiver_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    azimuth_deg DOUBLE PRECISION,
    gain_db DOUBLE PRECISION,
    UNIQUE (receiver_id, name)
);

CREATE TABLE IF NOT EXISTS decoders (
    decoder_id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    version TEXT NOT NULL DEFAULT '',
    options_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (name, version, options_json)
);

CREATE TABLE IF NOT EXISTS capture_sessions (
    session_id BIGSERIAL PRIMARY KEY,
    receiver_id BIGINT REFERENCES receivers(receiver_id) ON DELETE RESTRICT,
    name TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,
    source_kind TEXT NOT NULL,
    synthetic BOOLEAN NOT NULL DEFAULT FALSE,
    manifest_json JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE TABLE IF NOT EXISTS iq_files (
    iq_file_id BIGSERIAL PRIMARY KEY,
    session_id BIGINT REFERENCES capture_sessions(session_id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    sha256 CHAR(64) NOT NULL UNIQUE,
    format TEXT NOT NULL,
    sample_rate_hz DOUBLE PRECISION NOT NULL,
    center_freq_hz DOUBLE PRECISION,
    size_bytes BIGINT NOT NULL
);

CREATE TABLE IF NOT EXISTS aircraft_types (
    icao_type TEXT PRIMARY KEY,
    manufacturer TEXT,
    model TEXT,
    wake_category TEXT
);

CREATE TABLE IF NOT EXISTS aircraft (
    icao VARCHAR(7) PRIMARY KEY,
    registration TEXT,
    icao_type TEXT REFERENCES aircraft_types(icao_type) ON DELETE SET NULL,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS callsigns (
    callsign_id BIGSERIAL PRIMARY KEY,
    icao VARCHAR(7) NOT NULL REFERENCES aircraft(icao) ON DELETE CASCADE,
    callsign VARCHAR(16) NOT NULL,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (icao, callsign)
);

-- High-volume event tables, range-partitioned by day on `t` (UTC).

CREATE TABLE IF NOT EXISTS messages (
    message_id BIGINT GENERATED ALWAYS AS IDENTITY,
    t TIMESTAMPTZ NOT NULL,
    icao VARCHAR(7) NOT NULL REFERENCES aircraft(icao),
    df SMALLINT,
    tc SMALLINT,
    kind TEXT NOT NULL CHECK (kind IN ('position', 'velocity', 'ident', 'status', 'snapshot', 'other')),
    crc_ok BOOLEAN,
    raw_bytes BYTEA,
    dedup_key BYTEA NOT NULL,
    PRIMARY KEY (message_id, t),
    UNIQUE (dedup_key, t)
) PARTITION BY RANGE (t);

CREATE INDEX IF NOT EXISTS idx_messages_icao_t ON messages (icao, t DESC);

CREATE TABLE IF NOT EXISTS receptions (
    reception_id BIGINT GENERATED ALWAYS AS IDENTITY,
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    antenna_id BIGINT NOT NULL REFERENCES antennas(antenna_id),
    decoder_id BIGINT NOT NULL REFERENCES decoders(decoder_id),
    session_id BIGINT REFERENCES capture_sessions(session_id),
    t_recv TIMESTAMPTZ,
    rssi_dbfs REAL,
    PRIMARY KEY (reception_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE,
    UNIQUE (message_id, t, antenna_id, decoder_id)
) PARTITION BY RANGE (t);

CREATE INDEX IF NOT EXISTS idx_receptions_antenna_t ON receptions (antenna_id, t DESC);

CREATE TABLE IF NOT EXISTS positions (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    alt_baro_ft INTEGER,
    alt_geom_ft INTEGER,
    on_ground BOOLEAN,
    cpr_fmt SMALLINT,
    cpr_lat INTEGER,
    cpr_lon INTEGER,
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

CREATE TABLE IF NOT EXISTS velocities (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    gs_kt REAL,
    track_deg REAL,
    vrate_fpm INTEGER,
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

CREATE TABLE IF NOT EXISTS identifications (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    callsign_id BIGINT REFERENCES callsigns(callsign_id),
    squawk VARCHAR(4),
    category VARCHAR(8),
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

CREATE TABLE IF NOT EXISTS integrities (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    nic SMALLINT,
    nac_p SMALLINT,
    nac_v SMALLINT,
    sil SMALLINT,
    version SMALLINT,
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

-- Helper to pre-create daily partitions for all event tables.
CREATE OR REPLACE FUNCTION adsb_ensure_partitions(start_day DATE, num_days INTEGER)
RETURNS INTEGER
LANGUAGE plpgsql
AS $$
DECLARE
    d DATE;
    next_d DATE;
    suffix TEXT;
    tbl TEXT;
    created_count INTEGER := 0;
    tables TEXT[] := ARRAY[
        'messages', 'receptions', 'positions', 'velocities', 'identifications', 'integrities'
    ];
BEGIN
    IF num_days < 1 THEN
        RAISE EXCEPTION 'num_days must be >= 1, got %', num_days;
    END IF;
    FOR i IN 0..(num_days - 1) LOOP
        d := start_day + i;
        next_d := d + 1;
        suffix := to_char(d, 'YYYY_MM_DD');
        FOREACH tbl IN ARRAY tables LOOP
            IF to_regclass(format('%I', tbl || '_' || suffix)) IS NULL THEN
                EXECUTE format(
                    'CREATE TABLE %I PARTITION OF %I FOR VALUES FROM (%L) TO (%L)',
                    tbl || '_' || suffix,
                    tbl,
                    (d::timestamp AT TIME ZONE 'UTC'),
                    (next_d::timestamp AT TIME ZONE 'UTC')
                );
                created_count := created_count + 1;
            END IF;
        END LOOP;
    END LOOP;
    RETURN created_count;
END;
$$;

-- Create partitions for yesterday, today, and the next 5 days by default.
SELECT adsb_ensure_partitions((now() AT TIME ZONE 'UTC')::date - 1, 7);
