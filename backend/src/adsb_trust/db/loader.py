"""Bulk COPY-based loader for canonical recordings, Beast captures, and live batches."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import psycopg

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
    )


def _ensure_batch_partitions(
    conn: psycopg.Connection[tuple[object, ...]], batch: list[Observation]
) -> None:
    days: list[date] = [_ts(o.t).date() for o in batch]
    min_day = min(days)
    max_day = max(days)
    span = (max_day - min_day).days + 1
    conn.execute("SELECT adsb_ensure_partitions(%s, %s)", (min_day, span))


def load_batch(
    conn: psycopg.Connection[tuple[object, ...]],
    batch: list[Observation],
    ids: TargetIds,
) -> LoadStats:
    """Load one batch of observations into PostgreSQL using COPY + set-based SQL."""
    stats = LoadStats(observations_in=len(batch))
    if not batch:
        return stats

    with conn.transaction():
        _ensure_batch_partitions(conn, batch)

        conn.execute(
            """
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
                version SMALLINT
            ) ON COMMIT DROP
            """
        )

        cols = ", ".join(_STAGE_COLS)
        with conn.cursor().copy(f"COPY stage_obs ({cols}) FROM STDIN") as copy:
            for seq, obs in enumerate(batch):
                copy.write_row(_stage_row(seq, obs))

        conn.execute(
            """
            INSERT INTO aircraft (icao, first_seen, last_seen)
            SELECT icao, MIN(t), MAX(t)
            FROM stage_obs
            GROUP BY icao
            ON CONFLICT (icao) DO UPDATE SET
                first_seen = LEAST(aircraft.first_seen, EXCLUDED.first_seen),
                last_seen = GREATEST(aircraft.last_seen, EXCLUDED.last_seen)
            """
        )

        conn.execute(
            """
            INSERT INTO callsigns (icao, callsign, first_seen, last_seen)
            SELECT icao, callsign, MIN(t), MAX(t)
            FROM stage_obs
            WHERE callsign IS NOT NULL
            GROUP BY icao, callsign
            ON CONFLICT (icao, callsign) DO UPDATE SET
                first_seen = LEAST(callsigns.first_seen, EXCLUDED.first_seen),
                last_seen = GREATEST(callsigns.last_seen, EXCLUDED.last_seen)
            """
        )

        cur = conn.execute(
            """
            INSERT INTO messages (t, icao, df, tc, kind, crc_ok, raw_bytes, dedup_key)
            SELECT DISTINCT ON (s.dedup_key, floor(EXTRACT(EPOCH FROM s.t) / 2)::bigint)
                s.t, s.icao, s.df, s.tc, s.kind, s.crc_ok, s.raw_bytes, s.dedup_key
            FROM stage_obs s
            WHERE NOT EXISTS (
                SELECT 1
                FROM messages m
                WHERE m.dedup_key = s.dedup_key
                  AND m.t BETWEEN s.t - interval '1 second' AND s.t + interval '1 second'
            )
            ORDER BY s.dedup_key, floor(EXTRACT(EPOCH FROM s.t) / 2)::bigint, s.t
            ON CONFLICT (dedup_key, t) DO NOTHING
            """
        )
        stats.messages_inserted = max(cur.rowcount, 0)

        conn.execute(
            """
            CREATE TEMP TABLE stage_matched ON COMMIT DROP AS
            SELECT DISTINCT ON (s.seq)
                s.*,
                m.message_id,
                m.t AS message_t
            FROM stage_obs s
            JOIN messages m
              ON m.dedup_key = s.dedup_key
             AND m.t BETWEEN s.t - interval '1 second' AND s.t + interval '1 second'
            ORDER BY s.seq, abs(EXTRACT(EPOCH FROM (m.t - s.t)))
            """
        )

        cur = conn.execute(
            """
            INSERT INTO receptions (
                message_id, t, antenna_id, decoder_id, session_id, t_recv, rssi_dbfs
            )
            SELECT
                sm.message_id, sm.message_t, %s, %s, %s, sm.t_recv, sm.rssi_dbfs
            FROM stage_matched sm
            ON CONFLICT (message_id, t, antenna_id, decoder_id) DO NOTHING
            """,
            (ids.antenna_id, ids.decoder_id, ids.session_id),
        )
        stats.receptions_inserted = max(cur.rowcount, 0)

        cur = conn.execute(
            """
            INSERT INTO positions (
                message_id, t, lat, lon, alt_baro_ft, alt_geom_ft,
                on_ground, cpr_fmt, cpr_lat, cpr_lon
            )
            SELECT DISTINCT ON (sm.message_id, sm.message_t)
                sm.message_id, sm.message_t, sm.lat, sm.lon, sm.alt_baro_ft,
                sm.alt_geom_ft, sm.on_ground, sm.cpr_fmt, sm.cpr_lat, sm.cpr_lon
            FROM stage_matched sm
            WHERE sm.lat IS NOT NULL AND sm.lon IS NOT NULL
            ON CONFLICT (message_id, t) DO NOTHING
            """
        )
        stats.positions_inserted = max(cur.rowcount, 0)

        cur = conn.execute(
            """
            INSERT INTO velocities (message_id, t, gs_kt, track_deg, vrate_fpm)
            SELECT DISTINCT ON (sm.message_id, sm.message_t)
                sm.message_id, sm.message_t, sm.gs_kt, sm.track_deg, sm.vrate_fpm
            FROM stage_matched sm
            WHERE sm.gs_kt IS NOT NULL
               OR sm.track_deg IS NOT NULL
               OR sm.vrate_fpm IS NOT NULL
            ON CONFLICT (message_id, t) DO NOTHING
            """
        )
        stats.velocities_inserted = max(cur.rowcount, 0)

        cur = conn.execute(
            """
            INSERT INTO identifications (message_id, t, callsign_id, squawk, category)
            SELECT DISTINCT ON (sm.message_id, sm.message_t)
                sm.message_id, sm.message_t, c.callsign_id, sm.squawk, sm.category
            FROM stage_matched sm
            LEFT JOIN callsigns c
              ON c.icao = sm.icao AND c.callsign = sm.callsign
            WHERE c.callsign_id IS NOT NULL
               OR sm.squawk IS NOT NULL
               OR sm.category IS NOT NULL
            ON CONFLICT (message_id, t) DO NOTHING
            """
        )
        stats.identifications_inserted = max(cur.rowcount, 0)

        cur = conn.execute(
            """
            INSERT INTO integrities (message_id, t, nic, nac_p, nac_v, sil, version)
            SELECT DISTINCT ON (sm.message_id, sm.message_t)
                sm.message_id, sm.message_t, sm.nic, sm.nac_p, sm.nac_v, sm.sil, sm.version
            FROM stage_matched sm
            WHERE sm.nic IS NOT NULL
               OR sm.nac_p IS NOT NULL
               OR sm.nac_v IS NOT NULL
               OR sm.sil IS NOT NULL
               OR sm.version IS NOT NULL
            ON CONFLICT (message_id, t) DO NOTHING
            """
        )
        stats.integrities_inserted = max(cur.rowcount, 0)

    return stats


def load_observations(
    conn: psycopg.Connection[tuple[object, ...]],
    observations: Iterable[Observation],
    target: LoadTarget,
    *,
    batch_size: int = 2000,
    manifest_json: dict[str, object] | None = None,
) -> LoadStats:
    """Load an iterable of observations in batches into PostgreSQL."""
    with conn.transaction():
        ids = ensure_target_ids(conn, target, manifest_json=manifest_json)
    total = LoadStats()
    for batch in _chunked(observations, batch_size):
        part = load_batch(conn, batch, ids)
        total.observations_in += part.observations_in
        total.messages_inserted += part.messages_inserted
        total.receptions_inserted += part.receptions_inserted
        total.positions_inserted += part.positions_inserted
        total.velocities_inserted += part.velocities_inserted
        total.identifications_inserted += part.identifications_inserted
        total.integrities_inserted += part.integrities_inserted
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
) -> LoadStats:
    """Decode and load a raw Beast binary capture file."""
    result = beast_ingest.convert([beast_file.read_bytes()], clock_hz=clock_hz, t0=t0)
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
