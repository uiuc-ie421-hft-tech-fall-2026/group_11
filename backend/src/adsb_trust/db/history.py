"""What the globe asks the database (Phases 11 and 12): stored time range, trails, one aircraft's
details and track, and the aircraft registry import.

Every query is bounded in time on the partition key ``t``, so PostgreSQL reads only the hourly
partitions it needs (partition pruning). Results are plain dicts ready for JSON: times are seconds
since 1970, and unknown values are left out (CONVENTIONS.md).

ADS-B sends position and velocity in different messages (type codes 9-18 and 19), so a track point
takes speed and track from the same aircraft's nearest velocity message within ``VELOCITY_WINDOW``.

Sources:
    PostgreSQL 16 documentation: ``date_bin``
    (https://www.postgresql.org/docs/16/functions-datetime.html#FUNCTIONS-DATETIME-BIN),
    ``DISTINCT ON`` (https://www.postgresql.org/docs/16/sql-select.html#SQL-DISTINCT), LATERAL
    subqueries (https://www.postgresql.org/docs/16/queries-table-expressions.html#QUERIES-LATERAL),
    partition pruning (https://www.postgresql.org/docs/16/ddl-partitioning.html), read 2026-12-17.
    J. Sun, *The 1090 Megahertz Riddle*, 2nd ed., 2021, chapters on airborne position and
    velocity (https://mode-s.org/decode/).
    tar1090-db csv format ``icao;registration;type;flags;description;year;owner``
    (https://github.com/wiedehopf/tar1090-db/tree/csv; readsb ``--db-file``), read 2026-12-17.
"""

from __future__ import annotations

import gzip
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

VELOCITY_WINDOW = timedelta(seconds=5)
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)  # origin of the date_bin buckets

Json = dict[str, Any]


def _s(t: datetime) -> float:
    return round(t.timestamp(), 3)


def _clean(d: Json) -> Json:
    """Leave out unknown values."""
    return {k: v for k, v in d.items() if v is not None}


def _num(v: object) -> float | None:
    return None if v is None else round(float(str(v)), 2)


# --- stored time range ---------------------------------------------------------------------------

# Per antenna, newest and oldest reception: (antenna_id, t DESC) index, ordered partition scan.
_RANGE_SQL = """
    SELECT min(first_t), max(last_t) FROM (
        SELECT
            (SELECT min(r.t) FROM receptions r WHERE r.antenna_id = a.antenna_id) AS first_t,
            (SELECT max(r.t) FROM receptions r WHERE r.antenna_id = a.antenna_id) AS last_t
        FROM antennas a
    ) per_antenna
"""


def data_range(conn: psycopg.Connection[Any]) -> tuple[datetime, datetime] | None:
    """Oldest and newest stored reception, or ``None`` when nothing is stored."""
    row = conn.execute(_RANGE_SQL).fetchone()
    if row is None or row[0] is None or row[1] is None:
        return None
    return row[0], row[1]


# --- trails --------------------------------------------------------------------------------------

_TRAILS_SQL = """
    SELECT DISTINCT ON (m.icao, date_bin(%(step)s, p.t, %(origin)s))
        m.icao, p.t, p.lat, p.lon, p.alt_baro_ft, p.on_ground
    FROM positions p
    JOIN messages m ON m.message_id = p.message_id AND m.t = p.t
    WHERE p.t > %(since)s AND p.t <= %(until)s
      AND m.t > %(since)s AND m.t <= %(until)s
    ORDER BY m.icao, date_bin(%(step)s, p.t, %(origin)s), p.t DESC
"""


def trails(
    conn: psycopg.Connection[Any], until: datetime, minutes: float, step_s: float
) -> list[Json]:
    """Every aircraft's positions in the ``minutes`` before ``until``, one per ``step_s`` seconds
    (the newest in each step), oldest first."""
    rows = conn.execute(
        _TRAILS_SQL,
        {
            "since": until - timedelta(minutes=minutes),
            "until": until,
            "step": timedelta(seconds=step_s),
            "origin": EPOCH,
        },
    ).fetchall()
    by_icao: dict[str, list[Json]] = {}
    for icao, t, lat, lon, alt, ground in rows:
        by_icao.setdefault(icao, []).append(
            _clean({"t": _s(t), "lat": lat, "lon": lon, "alt_ft": alt, "ground": ground})
        )
    return [{"icao": icao, "points": pts} for icao, pts in sorted(by_icao.items())]


# --- one aircraft's track ------------------------------------------------------------------------

_TRACK_SQL = """
    WITH pts AS (
        SELECT DISTINCT ON (date_bin(%(step)s, p.t, %(origin)s))
            p.t, p.lat, p.lon, p.alt_baro_ft, p.on_ground
        FROM positions p
        JOIN messages m ON m.message_id = p.message_id AND m.t = p.t
        WHERE m.icao = %(icao)s
          AND m.t >= %(since)s AND m.t < %(until)s AND p.t >= %(since)s AND p.t < %(until)s
        ORDER BY date_bin(%(step)s, p.t, %(origin)s), p.t DESC
    )
    SELECT pts.t, pts.lat, pts.lon, pts.alt_baro_ft, pts.on_ground,
        v.gs_kt, v.track_deg, v.vrate_fpm
    FROM pts
    LEFT JOIN LATERAL (
        SELECT v.gs_kt, v.track_deg, v.vrate_fpm
        FROM messages mv
        JOIN velocities v ON v.message_id = mv.message_id AND v.t = mv.t
        WHERE mv.icao = %(icao)s
          AND mv.t BETWEEN pts.t - %(window)s AND pts.t + %(window)s
          AND v.t BETWEEN pts.t - %(window)s AND pts.t + %(window)s
        ORDER BY abs(EXTRACT(EPOCH FROM (mv.t - pts.t)))
        LIMIT 1
    ) v ON TRUE
    ORDER BY pts.t
"""


def track_rows(
    conn: psycopg.Connection[Any],
    icao: str,
    since: datetime,
    until: datetime,
    step_s: float = 0.0,
) -> list[tuple[Any, ...]]:
    """(t, lat, lon, alt_baro_ft, on_ground, gs_kt, track_deg, vrate_fpm) in time order; with
    ``step_s`` > 0 only the newest position in each step."""
    return conn.execute(
        _TRACK_SQL,
        {
            "icao": icao.lower(),
            "since": since,
            "until": until,
            # date_bin needs a positive stride; a microsecond keeps every stored position
            "step": timedelta(seconds=step_s) if step_s > 0 else timedelta(microseconds=1),
            "origin": EPOCH,
            "window": VELOCITY_WINDOW,
        },
    ).fetchall()


def track(
    conn: psycopg.Connection[Any], icao: str, since: datetime, until: datetime, step_s: float
) -> list[Json]:
    return [
        _clean(
            {
                "t": _s(t),
                "lat": lat,
                "lon": lon,
                "alt_ft": alt,
                "ground": ground,
                "gs_kt": _num(gs),
                "track_deg": _num(trk),
                "vrate_fpm": vr,
            }
        )  # fmt: skip
        for t, lat, lon, alt, ground, gs, trk, vr in track_rows(conn, icao, since, until, step_s)
    ]


# --- one aircraft's details ----------------------------------------------------------------------

_IDENTITY_SQL = """
    SELECT a.first_seen, a.last_seen,
        COALESCE(a.registration, g.registration), COALESCE(a.icao_type, g.icao_type),
        g.description, g.year, g.owner, ty.manufacturer, ty.model
    FROM aircraft a
    LEFT JOIN aircraft_registry g ON g.icao = a.icao
    LEFT JOIN aircraft_types ty ON ty.icao_type = COALESCE(a.icao_type, g.icao_type)
    WHERE a.icao = %s
"""

_CALLSIGNS_SQL = """
    SELECT callsign, first_seen, last_seen FROM callsigns
    WHERE icao = %s ORDER BY last_seen DESC LIMIT 20
"""

# The newest row of one message-type table for this aircraft in the window.
_LATEST_SQL = """
    SELECT {cols}
    FROM messages m
    JOIN {table} x ON x.message_id = m.message_id AND x.t = m.t
    {extra}
    WHERE m.icao = %(icao)s
      AND m.t >= %(since)s AND m.t <= %(until)s AND x.t >= %(since)s AND x.t <= %(until)s
    ORDER BY m.t DESC
    LIMIT 1
"""

_LATEST = {
    "position": (
        "positions", "x.t, x.lat, x.lon, x.alt_baro_ft, x.alt_geom_ft, x.on_ground", "",
        ("t", "lat", "lon", "alt_ft", "alt_geom_ft", "ground"),
    ),
    "velocity": (
        "velocities", "x.t, x.gs_kt, x.track_deg, x.vrate_fpm", "",
        ("t", "gs_kt", "track_deg", "vrate_fpm"),
    ),
    "identification": (
        "identifications", "x.t, c.callsign, x.squawk, x.category",
        "LEFT JOIN callsigns c ON c.callsign_id = x.callsign_id",
        ("t", "callsign", "squawk", "category"),
    ),
    "integrity": (
        "integrities", "x.t, x.nic, x.nac_p, x.nac_v, x.sil, x.version", "",
        ("t", "nic", "nac_p", "nac_v", "sil", "version"),
    ),
}  # fmt: skip

# This aircraft's messages first, then their receptions one by one through the (message_id, t)
# index. A plain join let the planner read every reception in the window (about a million rows
# after an hour of two antennas: 3 s, and up to 15 s on a busy machine).
_ANTENNAS_SQL = """
    WITH m AS MATERIALIZED (
        SELECT message_id, t FROM messages
        WHERE icao = %(icao)s AND t >= %(since)s AND t <= %(until)s
    )
    SELECT s.name, rc.name, a.name, count(*), avg(r.rssi_dbfs), max(r.t)
    FROM m
    CROSS JOIN LATERAL (
        SELECT x.antenna_id, x.rssi_dbfs, x.t FROM receptions x
        WHERE x.message_id = m.message_id AND x.t = m.t
    ) r
    JOIN antennas a ON a.antenna_id = r.antenna_id
    JOIN receivers rc ON rc.receiver_id = a.receiver_id
    JOIN sites s ON s.site_id = rc.site_id
    GROUP BY s.name, rc.name, a.name
    ORDER BY s.name, rc.name, a.name
"""

_MESSAGES_SQL = """
    SELECT count(*) FROM messages
    WHERE icao = %(icao)s AND t >= %(since)s AND t <= %(until)s
"""


def _jsonable(key: str, v: object) -> object:
    if isinstance(v, datetime):
        return _s(v)
    if isinstance(v, float):
        # coordinates to about 10 cm; speeds, angles and levels to 2 decimals
        return round(v, 6 if key in ("lat", "lon") else 2)
    return v


def aircraft_detail(
    conn: psycopg.Connection[Any], icao: str, until: datetime, hours: float
) -> Json | None:
    """Everything the click panel shows, or ``None`` if the aircraft was never heard."""
    icao = icao.lower()
    ident = conn.execute(_IDENTITY_SQL, (icao,)).fetchone()
    if ident is None:
        return None
    first, last, reg, typ, desc, year, owner, maker, model = ident
    since = until - timedelta(hours=hours)
    params = {"icao": icao, "since": since, "until": until}
    out: Json = _clean(
        {
            "icao": icao, "first_seen": _s(first), "last_seen": _s(last),
            "registration": reg, "icao_type": typ, "description": desc, "year": year,
            "owner": owner, "manufacturer": maker, "model": model,
            "window": {"since": _s(since), "until": _s(until)},
        }
    )  # fmt: skip
    out["callsigns"] = [
        {"callsign": c, "first_seen": _s(f), "last_seen": _s(la)}
        for c, f, la in conn.execute(_CALLSIGNS_SQL, (icao,)).fetchall()
    ]
    latest: Json = {}
    for name, (table, cols, extra, keys) in _LATEST.items():
        sql = _LATEST_SQL.format(cols=cols, table=table, extra=extra)
        row = conn.execute(sql, params).fetchone()
        if row is not None:
            latest[name] = _clean({k: _jsonable(k, v) for k, v in zip(keys, row, strict=True)})
    out["latest"] = latest
    out["antennas"] = [
        _clean(
            {
                "site": site,
                "receiver": rec,
                "antenna": ant,
                "receptions": int(n),
                "avg_rssi_dbfs": _num(rssi),
                "last_t": _s(lt),
            }
        )  # fmt: skip
        for site, rec, ant, n, rssi, lt in conn.execute(_ANTENNAS_SQL, params).fetchall()
    ]
    count = conn.execute(_MESSAGES_SQL, params).fetchone()
    out["messages"] = int(count[0]) if count is not None else 0
    return out


# --- aircraft registry import --------------------------------------------------------------------

_REGISTRY_COLS = ("icao", "registration", "icao_type", "description", "year", "owner")


def read_registry(path: Path) -> Iterator[tuple[str | int | None, ...]]:
    """Rows of a tar1090-db ``aircraft.csv.gz`` (or plain ``.csv``): unknown fields are None."""
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            parts = line.rstrip("\n").split(";")
            if len(parts) < 7 or len(parts[0]) != 6:
                continue
            icao, reg, typ, _flags, desc, year, owner = (p.strip() for p in parts[:7])
            yield (
                icao.lower(),
                reg or None,
                typ or None,
                desc or None,
                int(year) if year.isdigit() else None,
                owner or None,
            )


def import_registry(
    conn: psycopg.Connection[Any], path: Path, source: str, now: datetime
) -> tuple[int, int]:
    """Replace ``aircraft_registry`` with ``path`` and add missing ``aircraft_types`` (model: the
    most common description of the type). Returns (aircraft, new types)."""
    descriptions: dict[str, Counter[str]] = {}
    with conn.transaction():
        conn.execute("TRUNCATE aircraft_registry")
        seen: set[object] = set()
        with conn.cursor().copy(
            "COPY aircraft_registry (icao, registration, icao_type, description, year, owner, "
            "source, imported_at) FROM STDIN"
        ) as copy:
            for row in read_registry(path):
                if row[0] in seen:  # first entry wins
                    continue
                seen.add(row[0])
                typ, desc = row[2], row[3]
                if isinstance(typ, str) and isinstance(desc, str):
                    descriptions.setdefault(typ, Counter())[desc] += 1
                copy.write_row((*row, source, now))
        new_types = 0
        for typ, counts in sorted(descriptions.items()):
            cur = conn.execute(
                "INSERT INTO aircraft_types (icao_type, model) VALUES (%s, %s) "
                "ON CONFLICT (icao_type) DO NOTHING",
                (typ, counts.most_common(1)[0][0]),
            )
            new_types += max(cur.rowcount, 0)
    return len(seen), new_types
