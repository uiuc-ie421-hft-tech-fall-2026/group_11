-- Phase 6, plan 06-02: what each live writer is doing, and when a feed was not received.
--
-- writer_status: one row per writer run (capture session), refreshed about once a second.
--   covered_until: every frame the writer received before this time is in the database or in its
--   spool folder. A quiet sky still moves it forward; an outage does not.
-- feed_gaps: a span in which frames of one antenna and decoder were not received, because the
--   connection to the decoder was lost ('feed') or no writer was running ('writer').
--
-- Wall-clock times, like the live receptions they describe. Small tables, so not partitioned.

CREATE TABLE IF NOT EXISTS writer_status (
    session_id BIGINT PRIMARY KEY REFERENCES capture_sessions(session_id) ON DELETE CASCADE,
    antenna_id BIGINT NOT NULL REFERENCES antennas(antenna_id),
    decoder_id BIGINT NOT NULL REFERENCES decoders(decoder_id),
    source TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    heartbeat_at TIMESTAMPTZ NOT NULL,
    stopped_at TIMESTAMPTZ,
    feed_up BOOLEAN NOT NULL DEFAULT FALSE,
    covered_until TIMESTAMPTZ,
    msgs_received BIGINT NOT NULL DEFAULT 0,
    msgs_written BIGINT NOT NULL DEFAULT 0,
    queue_batches INTEGER NOT NULL DEFAULT 0,
    spool_batches INTEGER NOT NULL DEFAULT 0,
    db_errors BIGINT NOT NULL DEFAULT 0,
    tcp_reconnects BIGINT NOT NULL DEFAULT 0,
    last_flush_ms REAL
);

CREATE INDEX IF NOT EXISTS idx_writer_status_target
    ON writer_status (antenna_id, decoder_id, started_at DESC);

CREATE TABLE IF NOT EXISTS feed_gaps (
    gap_id BIGSERIAL PRIMARY KEY,
    antenna_id BIGINT NOT NULL REFERENCES antennas(antenna_id),
    decoder_id BIGINT NOT NULL REFERENCES decoders(decoder_id),
    session_id BIGINT REFERENCES capture_sessions(session_id) ON DELETE SET NULL,
    gap_start TIMESTAMPTZ NOT NULL,
    gap_end TIMESTAMPTZ NOT NULL,
    reason TEXT NOT NULL CHECK (reason IN ('feed', 'writer')),
    CHECK (gap_end >= gap_start),
    UNIQUE (antenna_id, decoder_id, gap_start)
);

CREATE INDEX IF NOT EXISTS idx_feed_gaps_end ON feed_gaps (gap_end DESC);
