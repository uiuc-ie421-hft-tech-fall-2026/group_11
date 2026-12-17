-- 002: hourly partitions, every reception kept, and a table per remaining message type.
--
-- Professor Lariviere asked for partitions per hour (500-2000 messages/s per antenna, 4-8 or more
-- antennas) and separate tables per message type (Discord, December 2026).

-- The same bytes can be sent twice, so (dedup_key, t) is for lookups, not a uniqueness rule.
ALTER TABLE messages DROP CONSTRAINT IF EXISTS messages_dedup_key_t_key;
CREATE INDEX IF NOT EXISTS idx_messages_dedup_t ON messages (dedup_key, t);

-- DF 0, 4, 16, 20: altitude, sent when a radar or another aircraft asks.
CREATE TABLE IF NOT EXISTS altitude_replies (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    alt_baro_ft INTEGER,
    flight_status SMALLINT,
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

-- DF 5, 21: squawk code, sent when a radar asks.
CREATE TABLE IF NOT EXISTS identity_replies (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    squawk VARCHAR(4),
    flight_status SMALLINT,
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

-- DF 11: "I am here", address and capability only.
CREATE TABLE IF NOT EXISTS all_call_replies (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    capability SMALLINT,
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

-- DF 17/18 type code 28: emergency state and squawk.
CREATE TABLE IF NOT EXISTS emergency_statuses (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    emergency_state SMALLINT,
    squawk VARCHAR(4),
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

-- DF 17/18 type code 29: what the autopilot is set to.
CREATE TABLE IF NOT EXISTS target_states (
    message_id BIGINT NOT NULL,
    t TIMESTAMPTZ NOT NULL,
    selected_alt_ft INTEGER,
    selected_alt_source TEXT,
    selected_heading_deg REAL,
    PRIMARY KEY (message_id, t),
    FOREIGN KEY (message_id, t) REFERENCES messages(message_id, t) ON DELETE CASCADE
) PARTITION BY RANGE (t);

-- Drop the empty daily partitions that 001 made. Days that already hold data stay as they are.
DO $$
DECLARE
    part TEXT;
    day TEXT;
    used BOOLEAN;
BEGIN
    FOR day IN
        SELECT substring(c.relname FROM '\d{4}_\d{2}_\d{2}$')
        FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
        WHERE i.inhparent = 'messages'::regclass AND c.relname ~ '^messages_\d{4}_\d{2}_\d{2}$'
    LOOP
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I)', 'messages_' || day) INTO used;
        CONTINUE WHEN used;
        FOREACH part IN ARRAY ARRAY[
            'receptions', 'positions', 'velocities', 'identifications', 'integrities', 'messages'
        ] LOOP
            EXECUTE format('ALTER TABLE %I DETACH PARTITION %I', part, part || '_' || day);
            EXECUTE format('DROP TABLE %I', part || '_' || day);
        END LOOP;
    END LOOP;
END;
$$;

DROP FUNCTION IF EXISTS adsb_ensure_partitions(DATE, INTEGER);

-- Create the hourly partitions that contain the given times; returns how many tables it made.
-- Safe to call from several writers at once.
CREATE OR REPLACE FUNCTION adsb_ensure_hours(times TIMESTAMPTZ[])
RETURNS INTEGER
LANGUAGE plpgsql
AS $$
DECLARE
    hour_start TIMESTAMP;  -- UTC
    tbl TEXT;
    suffix TEXT;
    made INTEGER := 0;
    locked BOOLEAN := FALSE;
    tables TEXT[] := ARRAY[
        'messages', 'receptions', 'positions', 'velocities', 'identifications', 'integrities',
        'altitude_replies', 'identity_replies', 'all_call_replies', 'emergency_statuses',
        'target_states'
    ];
BEGIN
    FOR hour_start IN
        SELECT DISTINCT date_trunc('hour', x AT TIME ZONE 'UTC') FROM unnest(times) AS x ORDER BY 1
    LOOP
        FOREACH tbl IN ARRAY tables LOOP
            suffix := to_char(hour_start, 'YYYY_MM_DD_HH24');
            -- a daily partition from before this migration already covers the hour
            CONTINUE WHEN to_regclass(tbl || '_' || to_char(hour_start, 'YYYY_MM_DD')) IS NOT NULL;
            CONTINUE WHEN to_regclass(tbl || '_' || suffix) IS NOT NULL;
            IF NOT locked THEN
                PERFORM pg_advisory_xact_lock(hashtext('adsb_partitions'));
                locked := TRUE;
                CONTINUE WHEN to_regclass(tbl || '_' || suffix) IS NOT NULL;
            END IF;
            EXECUTE format(
                'CREATE TABLE IF NOT EXISTS %I PARTITION OF %I FOR VALUES FROM (%L) TO (%L)',
                tbl || '_' || suffix,
                tbl,
                hour_start AT TIME ZONE 'UTC',
                (hour_start + interval '1 hour') AT TIME ZONE 'UTC'
            );
            made := made + 1;
        END LOOP;
    END LOOP;
    RETURN made;
END;
$$;
