"""Example analytical queries for the normalized ADS-B database (DB-06)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg

from adsb_trust.db.history import track_rows


@dataclass(frozen=True)
class AntennaHourlyCount:
    hour_utc: datetime
    receiver: str
    antenna: str
    aircraft_count: int


@dataclass(frozen=True)
class TrackPoint:
    t: datetime
    lat: float
    lon: float
    alt_baro_ft: int | None
    gs_kt: float | None
    track_deg: float | None


@dataclass(frozen=True)
class ReceiverStats:
    receiver: str
    message_count: int
    avg_rssi_dbfs: float | None
    min_rssi_dbfs: float | None
    max_rssi_dbfs: float | None


def aircraft_per_hour_per_antenna(
    conn: psycopg.Connection[tuple[object, ...]],
    start: datetime,
    end: datetime,
) -> list[AntennaHourlyCount]:
    """Distinct aircraft heard per UTC hour and antenna in ``[start, end)``."""
    rows = conn.execute(
        """
        SELECT
            date_trunc('hour', r.t) AS hour_utc,
            rec.name AS receiver,
            a.name AS antenna,
            COUNT(DISTINCT m.icao) AS aircraft_count
        FROM receptions r
        JOIN messages m ON m.message_id = r.message_id AND m.t = r.t
        JOIN antennas a ON a.antenna_id = r.antenna_id
        JOIN receivers rec ON rec.receiver_id = a.receiver_id
        WHERE r.t >= %s AND r.t < %s
        GROUP BY 1, 2, 3
        ORDER BY 1, 2, 3
        """,
        (start, end),
    ).fetchall()
    return [
        AntennaHourlyCount(
            hour_utc=row[0],  # type: ignore[arg-type]
            receiver=str(row[1]),
            antenna=str(row[2]),
            aircraft_count=int(str(row[3])),
        )
        for row in rows
    ]


def aircraft_track(
    conn: psycopg.Connection[tuple[object, ...]],
    icao: str,
    start: datetime,
    end: datetime,
) -> list[TrackPoint]:
    """Ordered position points for an aircraft; speed and track from its nearest velocity message
    (ADS-B never sends them in the position message itself)."""
    return [
        TrackPoint(
            t=t,
            lat=float(lat),
            lon=float(lon),
            alt_baro_ft=int(alt) if alt is not None else None,
            gs_kt=float(gs) if gs is not None else None,
            track_deg=float(trk) if trk is not None else None,
        )
        for t, lat, lon, alt, _ground, gs, trk, _vr in track_rows(conn, icao, start, end)
    ]


def receiver_message_stats(
    conn: psycopg.Connection[tuple[object, ...]],
    start: datetime,
    end: datetime,
) -> list[ReceiverStats]:
    """Reception counts and RSSI summary per receiver in ``[start, end)``."""
    rows = conn.execute(
        """
        SELECT
            rec.name AS receiver,
            COUNT(*) AS message_count,
            AVG(r.rssi_dbfs)::double precision AS avg_rssi_dbfs,
            MIN(r.rssi_dbfs)::double precision AS min_rssi_dbfs,
            MAX(r.rssi_dbfs)::double precision AS max_rssi_dbfs
        FROM receptions r
        JOIN antennas a ON a.antenna_id = r.antenna_id
        JOIN receivers rec ON rec.receiver_id = a.receiver_id
        WHERE r.t >= %s AND r.t < %s
        GROUP BY rec.name
        ORDER BY rec.name
        """,
        (start, end),
    ).fetchall()
    return [
        ReceiverStats(
            receiver=str(row[0]),
            message_count=int(str(row[1])),
            avg_rssi_dbfs=round(float(str(row[2])), 2) if row[2] is not None else None,
            min_rssi_dbfs=round(float(str(row[3])), 2) if row[3] is not None else None,
            max_rssi_dbfs=round(float(str(row[4])), 2) if row[4] is not None else None,
        )
        for row in rows
    ]
