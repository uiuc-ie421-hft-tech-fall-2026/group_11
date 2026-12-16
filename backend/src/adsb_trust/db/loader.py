"""Bulk COPY-based loader for canonical recordings, Beast captures, and live batches.

Each batch is copied into a temporary table, matched with what is stored, and inserted with joins
that fill in the foreign keys (Professor Lariviere's advice, December 2026).

Every message an antenna hears is kept, also when the aircraft sends the same bytes again. Two
receptions are the same transmission only if they come from different antennas (or decoders), have
the same bytes and lie within ``match_window_s``; each one is paired with the nearest in time.
Loading the same input again adds nothing, because the reception time is already there.

Several writers can load at once. The matching has to see what the others have stored, so that part
runs one batch at a time behind an advisory lock; copying and decoding run in parallel.

Sources:
    PostgreSQL documentation: COPY, table partitioning, and advisory locks,
    https://www.postgresql.org/docs/16/sql-copy.html ,
    https://www.postgresql.org/docs/16/ddl-partitioning.html ,
    https://www.postgresql.org/docs/16/explicit-locking.html#ADVISORY-LOCKS
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, fields
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from adsb_trust.db.details import DETAIL_COLS, details
from adsb_trust.ingest import beast as beast_ingest
from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import obs_path, read_manifest
from adsb_trust.schema.observation import Observation

_STAGE_COLS = (
    "seq",
    "t",
    "t_recv",
    "icao",
    "df",
    "tc",
    "kind",
    "crc_ok",
    "raw_bytes",
    "dedup_key",
    "rssi_dbfs",
    "lat",
    "lon",
    "alt_baro_ft",
    "alt_geom_ft",
    "on_ground",
    "cpr_fmt",
    "cpr_lat",
    "cpr_lon",
    "gs_kt",
    "track_deg",
    "vrate_fpm",
    "callsign",
    "squawk",
    "category",
    "nic",
    "nac_p",
    "nac_v",
    "sil",
    "version",
    *DETAIL_COLS,
)

#: Same bytes on two antennas within this time are one transmission. Replies can repeat after a few
#: milliseconds, so it must stay small; live clocks agree to a few milliseconds.
DEFAULT_MATCH_WINDOW_S = 0.02
_RETRY = (
    psycopg.errors.DeadlockDetected,
    psycopg.errors.SerializationFailure,
    psycopg.errors.LockNotAvailable,
)


@dataclass(frozen=True)
class LoadTarget:
    """Metadata identifying the site, receiver, antenna, decoder, and session."""

    site_name: str = "default"
    receiver_name: str = "default"
    antenna_name: str = "default"
    decoder_name: str = "readsb"
    decoder_version: str = ""
    session_name: str | None = None
    source_kind: str = "recording"
    synthetic: bool = False
    lat: float | None = None
    lon: float | None = None
    alt_m: float | None = None
    provenance: str = "unknown"


@dataclass(frozen=True)
class TargetIds:
    site_id: int
    receiver_id: int
    antenna_id: int
    decoder_id: int
    session_id: int


@dataclass
class LoadStats:
    observations_in: int = 0
    messages_inserted: int = 0
    receptions_inserted: int = 0
    positions_inserted: int = 0
    velocities_inserted: int = 0
    identifications_inserted: int = 0
    integrities_inserted: int = 0
    other_types_inserted: int = 0

    def add(self, o: LoadStats) -> None:
        for f in fields(self):
            setattr(self, f.name, getattr(self, f.name) + getattr(o, f.name))


def compute_dedup_key(obs: Observation) -> bytes:
    """Stable digest identifying a transmitted frame for cross-antenna deduplication."""
    if obs.raw is not None:
        return hashlib.sha256(bytes.fromhex(obs.raw)).digest()
    payload = (
        f"{obs.icao}|{obs.kind}|{obs.df}|{obs.tc}|{obs.lat}|{obs.lon}|"
        f"{obs.alt_baro_ft}|{obs.gs_kt}|{obs.track_deg}|{obs.callsign}|{obs.squawk}"
    )
    return hashlib.sha256(payload.encode("utf-8")).digest()


def _ts(epoch_s: float) -> datetime:
    return datetime.fromtimestamp(epoch_s, tz=UTC)


def _chunked(items: Iterable[Observation], size: int) -> Iterator[list[Observation]]:
    batch: list[Observation] = []
    for item in items:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def ensure_target_ids(
    conn: psycopg.Connection[tuple[object, ...]],
    target: LoadTarget,
    *,
    started_at: datetime | None = None,
    manifest_json: dict[str, object] | None = None,
) -> TargetIds:
    """Upsert site, receiver, antenna, decoder, and create a capture session."""
    site_row = conn.execute(
        """
        INSERT INTO sites (name, lat, lon, alt_m, provenance)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (name) DO UPDATE SET
            lat = COALESCE(EXCLUDED.lat, sites.lat),
            lon = COALESCE(EXCLUDED.lon, sites.lon),
            alt_m = COALESCE(EXCLUDED.alt_m, sites.alt_m),
            provenance = CASE
                WHEN EXCLUDED.provenance <> 'unknown' THEN EXCLUDED.provenance
                ELSE sites.provenance
            END
        RETURNING site_id
        """,
        (target.site_name, target.lat, target.lon, target.alt_m, target.provenance),
    ).fetchone()
    assert site_row is not None
    site_id = int(str(site_row[0]))

    rec_row = conn.execute(
        """
        INSERT INTO receivers (site_id, name)
        VALUES (%s, %s)
        ON CONFLICT (name) DO UPDATE SET site_id = EXCLUDED.site_id
        RETURNING receiver_id
        """,
        (site_id, target.receiver_name),
    ).fetchone()
    assert rec_row is not None
    receiver_id = int(str(rec_row[0]))

    ant_row = conn.execute(
        """
        INSERT INTO antennas (receiver_id, name)
        VALUES (%s, %s)
        ON CONFLICT (receiver_id, name) DO UPDATE SET name = EXCLUDED.name
        RETURNING antenna_id
        """,
        (receiver_id, target.antenna_name),
    ).fetchone()
    assert ant_row is not None
    antenna_id = int(str(ant_row[0]))

    dec_row = conn.execute(
        """
        INSERT INTO decoders (name, version, options_json)
        VALUES (%s, %s, '{}'::jsonb)
        ON CONFLICT (name, version, options_json) DO UPDATE SET name = EXCLUDED.name
        RETURNING decoder_id
        """,
        (target.decoder_name, target.decoder_version),
    ).fetchone()
    assert dec_row is not None
    decoder_id = int(str(dec_row[0]))

    sess_name = target.session_name or f"{target.source_kind}-{datetime.now(UTC).isoformat()}"
    sess_row = conn.execute(
        """
        INSERT INTO capture_sessions (
            receiver_id, name, started_at, source_kind, synthetic, manifest_json
        )
        VALUES (%s, %s, %s, %s, %s, %s::jsonb)
        RETURNING session_id
        """,
        (
            receiver_id,
            sess_name,
            started_at or datetime.now(UTC),
            target.source_kind,
            target.synthetic,
            json.dumps(manifest_json or {}),
        ),
    ).fetchone()
    assert sess_row is not None
    return TargetIds(
        site_id=site_id,
        receiver_id=receiver_id,
        antenna_id=antenna_id,
        decoder_id=decoder_id,
        session_id=int(str(sess_row[0])),
    )


def _stage_row(seq: int, obs: Observation) -> tuple[object, ...]:
    raw_bytes = bytes.fromhex(obs.raw) if obs.raw is not None else None
    t_dt = _ts(obs.t)
    t_recv_dt = _ts(obs.t_recv) if obs.t_recv is not None else t_dt
    return (
        seq,
        t_dt,
        t_recv_dt,
        obs.icao,
        obs.df,
        obs.tc,
        obs.kind,
        obs.crc_ok,
        raw_bytes,
        compute_dedup_key(obs),
        obs.rssi_dbfs,
        obs.lat,
        obs.lon,
        obs.alt_baro_ft,
        obs.alt_geom_ft,
        obs.on_ground,
        obs.cpr_fmt,
        obs.cpr_lat,
        obs.cpr_lon,
        obs.gs_kt,
        obs.track_deg,
        obs.vrate_fpm,
        obs.callsign,
        obs.squawk,
        obs.category,
        obs.nic,
        obs.nac_p,
        obs.nac_v,
        obs.sil,
        obs.version,
        *details(obs.raw, obs.df, obs.tc, obs.crc_ok),
    )


def ensure_hours(conn: psycopg.Connection[tuple[object, ...]], times: Iterable[datetime]) -> int:
    """Create the hourly partitions that hold ``times``; commits one hour at a time."""
    made = 0
    for hour in sorted({t.replace(minute=0, second=0, microsecond=0) for t in times}):
        with conn.transaction():
            row = conn.execute(
                "SELECT adsb_ensure_hours(ARRAY[%s::timestamptz])", (hour,)
            ).fetchone()
        made += int(str(row[0])) if row is not None else 0
    return made


_STAGE_SQL = """
    CREATE TEMP TABLE stage_obs (
        seq INTEGER NOT NULL,
        t TIMESTAMPTZ NOT NULL,
        t_recv TIMESTAMPTZ NOT NULL,
        icao VARCHAR(7) NOT NULL,
        df SMALLINT,
        tc SMALLINT,
        kind TEXT NOT NULL,
        crc_ok BOOLEAN,
        raw_bytes BYTEA,
        dedup_key BYTEA NOT NULL,
        rssi_dbfs REAL,
        lat DOUBLE PRECISION,
        lon DOUBLE PRECISION,
        alt_baro_ft INTEGER,
        alt_geom_ft INTEGER,
        on_ground BOOLEAN,
        cpr_fmt SMALLINT,
        cpr_lat INTEGER,
        cpr_lon INTEGER,
        gs_kt REAL,
        track_deg REAL,
        vrate_fpm INTEGER,
        callsign VARCHAR(16),
        squawk VARCHAR(4),
        category VARCHAR(8),
        nic SMALLINT,
        nac_p SMALLINT,
        nac_v SMALLINT,
        sil SMALLINT,
        version SMALLINT,
        reply_alt_ft INTEGER,
        reply_squawk VARCHAR(4),
        flight_status SMALLINT,
        capability SMALLINT,
        emergency_state SMALLINT,
        selected_alt_ft INTEGER,
        selected_alt_source TEXT,
        selected_heading_deg REAL
    ) ON COMMIT DROP
"""

# Receptions stored by an earlier load of the same input.
_DROP_LOADED_SQL = """
    DELETE FROM stage_obs s
    USING messages m, receptions r
    WHERE m.dedup_key = s.dedup_key
      AND m.t BETWEEN s.t - %(window)s AND s.t + %(window)s
      AND m.t BETWEEN %(lo)s AND %(hi)s
      AND r.message_id = m.message_id AND r.t = m.t
      AND r.t BETWEEN %(lo)s AND %(hi)s
      AND r.antenna_id = %(antenna)s AND r.decoder_id = %(decoder)s
      AND r.t_recv = s.t_recv
"""

# Pair each staged row with a stored transmission that this antenna has not reported yet, when each
# is the other's nearest. Rows without a partner become new transmissions.
_MATCH_SQL = """
    CREATE TEMP TABLE stage_matched ON COMMIT DROP AS
    WITH candidates AS (
        SELECT s.seq, m.message_id, m.t, abs(EXTRACT(EPOCH FROM (m.t - s.t))) AS gap
        FROM stage_obs s
        JOIN messages m
          ON m.dedup_key = s.dedup_key
         AND m.t BETWEEN s.t - %(window)s AND s.t + %(window)s
         AND m.t BETWEEN %(lo)s AND %(hi)s
        WHERE NOT EXISTS (
            SELECT 1 FROM receptions r
            WHERE r.message_id = m.message_id AND r.t = m.t
              AND r.t BETWEEN %(lo)s AND %(hi)s
              AND r.antenna_id = %(antenna)s AND r.decoder_id = %(decoder)s
        )
    ), ranked AS (
        SELECT *,
            row_number() OVER (PARTITION BY seq ORDER BY gap, message_id) AS for_row,
            row_number() OVER (PARTITION BY message_id ORDER BY gap, seq) AS for_message
        FROM candidates
    )
    SELECT s.*,
        COALESCE(p.message_id, nextval(pg_get_serial_sequence('messages', 'message_id')))
            AS message_id,
        COALESCE(p.t, s.t) AS message_t,
        p.seq IS NULL AS is_new
    FROM stage_obs s
    LEFT JOIN ranked p ON p.seq = s.seq AND p.for_row = 1 AND p.for_message = 1
"""

# (counter, statement), run in this order. Aircraft are updated in address order.
_INSERT_SQL: tuple[tuple[str | None, str], ...] = (
    (
        None,
        """
        INSERT INTO aircraft (icao, first_seen, last_seen)
        SELECT icao, MIN(t), MAX(t) FROM stage_matched GROUP BY icao ORDER BY icao
        ON CONFLICT (icao) DO UPDATE SET
            first_seen = LEAST(aircraft.first_seen, EXCLUDED.first_seen),
            last_seen = GREATEST(aircraft.last_seen, EXCLUDED.last_seen)
        """,
    ),
    (
        None,
        """
        INSERT INTO callsigns (icao, callsign, first_seen, last_seen)
        SELECT icao, callsign, MIN(t), MAX(t)
        FROM stage_matched WHERE callsign IS NOT NULL
        GROUP BY icao, callsign ORDER BY icao, callsign
        ON CONFLICT (icao, callsign) DO UPDATE SET
            first_seen = LEAST(callsigns.first_seen, EXCLUDED.first_seen),
            last_seen = GREATEST(callsigns.last_seen, EXCLUDED.last_seen)
        """,
    ),
    (
        "messages_inserted",
        """
        INSERT INTO messages (message_id, t, icao, df, tc, kind, crc_ok, raw_bytes, dedup_key)
        OVERRIDING SYSTEM VALUE
        SELECT message_id, t, icao, df, tc, kind, crc_ok, raw_bytes, dedup_key
        FROM stage_matched WHERE is_new
        """,
    ),
    (
        "receptions_inserted",
        """
        INSERT INTO receptions (
            message_id, t, antenna_id, decoder_id, session_id, t_recv, rssi_dbfs
        )
        SELECT message_id, message_t, %(antenna)s, %(decoder)s, %(session)s, t_recv, rssi_dbfs
        FROM stage_matched
        """,
    ),
    (
        # also for transmissions already stored: this antenna may know the position when the
        # first one had only heard half of the even/odd pair
        "positions_inserted",
        """
        INSERT INTO positions (
            message_id, t, lat, lon, alt_baro_ft, alt_geom_ft,
            on_ground, cpr_fmt, cpr_lat, cpr_lon
        )
        SELECT message_id, message_t, lat, lon, alt_baro_ft, alt_geom_ft,
            on_ground, cpr_fmt, cpr_lat, cpr_lon
        FROM stage_matched WHERE lat IS NOT NULL AND lon IS NOT NULL
        ON CONFLICT (message_id, t) DO NOTHING
        """,
    ),
    (
        "velocities_inserted",
        """
        INSERT INTO velocities (message_id, t, gs_kt, track_deg, vrate_fpm)
        SELECT message_id, t, gs_kt, track_deg, vrate_fpm
        FROM stage_matched
        WHERE is_new AND COALESCE(gs_kt, track_deg, vrate_fpm) IS NOT NULL
        """,
    ),
    (
        "identifications_inserted",
        """
        INSERT INTO identifications (message_id, t, callsign_id, squawk, category)
        SELECT s.message_id, s.t, c.callsign_id, s.squawk, s.category
        FROM stage_matched s
        LEFT JOIN callsigns c ON c.icao = s.icao AND c.callsign = s.callsign
        WHERE s.is_new AND COALESCE(s.callsign, s.squawk, s.category) IS NOT NULL
        """,
    ),
    (
        "integrities_inserted",
        """
        INSERT INTO integrities (message_id, t, nic, nac_p, nac_v, sil, version)
        SELECT message_id, t, nic, nac_p, nac_v, sil, version
        FROM stage_matched
        WHERE is_new AND COALESCE(nic, nac_p, nac_v, sil, version) IS NOT NULL
        """,
    ),
    (
        "other_types_inserted",
        """
        INSERT INTO altitude_replies (message_id, t, alt_baro_ft, flight_status)
        SELECT message_id, t, reply_alt_ft, flight_status
        FROM stage_matched WHERE is_new AND raw_bytes IS NOT NULL AND df IN (0, 4, 16, 20)
        """,
    ),
    (
        "other_types_inserted",
        """
        INSERT INTO identity_replies (message_id, t, squawk, flight_status)
        SELECT message_id, t, reply_squawk, flight_status
        FROM stage_matched WHERE is_new AND raw_bytes IS NOT NULL AND df IN (5, 21)
        """,
    ),
    (
        "other_types_inserted",
        """
        INSERT INTO all_call_replies (message_id, t, capability)
        SELECT message_id, t, capability
        FROM stage_matched WHERE is_new AND raw_bytes IS NOT NULL AND df = 11
        """,
    ),
    (
        "other_types_inserted",
        """
        INSERT INTO emergency_statuses (message_id, t, emergency_state, squawk)
        SELECT message_id, t, emergency_state, reply_squawk
        FROM stage_matched
        WHERE is_new AND crc_ok AND tc = 28
          AND COALESCE(emergency_state::text, reply_squawk) IS NOT NULL
        """,
    ),
    (
        "other_types_inserted",
        """
        INSERT INTO target_states (
            message_id, t, selected_alt_ft, selected_alt_source, selected_heading_deg
        )
        SELECT message_id, t, selected_alt_ft, selected_alt_source, selected_heading_deg
        FROM stage_matched
        WHERE is_new AND crc_ok AND tc = 29
          AND COALESCE(selected_alt_ft, selected_heading_deg) IS NOT NULL
        """,
    ),
)


def load_batch(
    conn: psycopg.Connection[tuple[object, ...]],
    batch: list[Observation],
    ids: TargetIds,
    *,
    match_window_s: float = DEFAULT_MATCH_WINDOW_S,
    attempts: int = 5,
) -> LoadStats:
    """Store one batch from one antenna, all or nothing; retried if the server breaks a deadlock."""
    if not batch:
        return LoadStats()
    rows: dict[tuple[object, object], tuple[object, ...]] = {}
    for seq, obs in enumerate(batch):
        row = _stage_row(seq, obs)
        rows.setdefault((row[9], row[2]), row)  # same bytes at the same instant: one reception
    ensure_hours(conn, (_ts(o.t) for o in batch))
    for attempt in range(1, attempts + 1):
        try:
            return _load_once(conn, list(rows.values()), len(batch), ids, match_window_s)
        except _RETRY:
            if attempt == attempts:
                raise
            time.sleep(0.05 * 2**attempt)
    raise AssertionError("unreachable")


def _load_once(
    conn: psycopg.Connection[tuple[object, ...]],
    rows: list[tuple[object, ...]],
    observations: int,
    ids: TargetIds,
    match_window_s: float,
) -> LoadStats:
    stats = LoadStats(observations_in=observations)
    window = timedelta(seconds=match_window_s)
    times = [r[1] for r in rows]
    params = {
        "window": window,
        "lo": min(times) - window,  # type: ignore[type-var,operator]
        "hi": max(times) + window,  # type: ignore[type-var,operator]
        "antenna": ids.antenna_id,
        "decoder": ids.decoder_id,
        "session": ids.session_id,
    }
    with conn.transaction():
        conn.execute(_STAGE_SQL)
        with conn.cursor().copy(f"COPY stage_obs ({', '.join(_STAGE_COLS)}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('adsb_match'))")
        conn.execute(_DROP_LOADED_SQL, params)
        conn.execute(_MATCH_SQL, params)
        for counter, sql in _INSERT_SQL:
            cur = conn.execute(sql, params if "%(" in sql else None)
            if counter is not None:
                setattr(stats, counter, getattr(stats, counter) + max(cur.rowcount, 0))
    return stats


def load_observations(
    conn: psycopg.Connection[tuple[object, ...]],
    observations: Iterable[Observation],
    target: LoadTarget,
    *,
    batch_size: int = 2000,
    manifest_json: dict[str, object] | None = None,
    match_window_s: float = DEFAULT_MATCH_WINDOW_S,
) -> LoadStats:
    """Load an iterable of observations in batches into PostgreSQL."""
    with conn.transaction():
        ids = ensure_target_ids(conn, target, manifest_json=manifest_json)
    total = LoadStats()
    for batch in _chunked(observations, batch_size):
        total.add(load_batch(conn, batch, ids, match_window_s=match_window_s))
    return total


def load_recording(
    conn: psycopg.Connection[tuple[object, ...]],
    recording_dir: Path,
    target: LoadTarget,
    *,
    batch_size: int = 2000,
) -> LoadStats:
    """Load a Phase 1 canonical recording folder (obs.jsonl + manifest.json)."""
    manifest = read_manifest(recording_dir)
    resolved_target = LoadTarget(
        site_name=target.site_name,
        receiver_name=target.receiver_name,
        antenna_name=target.antenna_name,
        decoder_name=target.decoder_name,
        decoder_version=target.decoder_version,
        session_name=target.session_name or manifest.name,
        source_kind=manifest.source.format,
        synthetic=manifest.synthetic,
        lat=manifest.receiver.lat if target.lat is None else target.lat,
        lon=manifest.receiver.lon if target.lon is None else target.lon,
        alt_m=manifest.receiver.alt_m if target.alt_m is None else target.alt_m,
        provenance=(
            manifest.receiver.provenance if target.provenance == "unknown" else target.provenance
        ),
    )
    obs_iter = read_observations(obs_path(recording_dir))
    return load_observations(
        conn,
        obs_iter,
        resolved_target,
        batch_size=batch_size,
        manifest_json=manifest.model_dump(mode="json"),
    )


def load_beast_file(
    conn: psycopg.Connection[tuple[object, ...]],
    beast_file: Path,
    target: LoadTarget,
    *,
    clock_hz: float = beast_ingest.DEFAULT_CLOCK_HZ,
    t0: float | None = None,
    batch_size: int = 2000,
    surface_ref: tuple[float, float] | None = None,
) -> LoadStats:
    """Decode and load a raw Beast binary capture file."""
    result = beast_ingest.convert(
        [beast_file.read_bytes()], clock_hz=clock_hz, t0=t0, surface_ref=surface_ref
    )
    resolved_target = LoadTarget(
        site_name=target.site_name,
        receiver_name=target.receiver_name,
        antenna_name=target.antenna_name,
        decoder_name=target.decoder_name,
        decoder_version=target.decoder_version,
        session_name=target.session_name or beast_file.name,
        source_kind="beast",
        synthetic=target.synthetic,
        lat=target.lat,
        lon=target.lon,
        alt_m=target.alt_m,
        provenance=target.provenance,
    )
    return load_observations(conn, result.observations, resolved_target, batch_size=batch_size)
