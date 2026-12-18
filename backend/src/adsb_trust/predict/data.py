"""Read tracks from the database for ``evaluate``.

Positions and velocities are read in two queries and kept apart (see ``track``): matching each
position with the nearest velocity, as the API's track does for display, may take one from after
it, which a predictor must never see.

Sources: none needed (queries on our own schema, docs/database.md).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

import psycopg

from adsb_trust.predict.track import Fix, Segment, Vel, split

_POSITIONS_SQL = """
    SELECT m.icao, p.t, p.lat, p.lon, p.alt_baro_ft, p.on_ground
    FROM positions p
    JOIN messages m ON m.message_id = p.message_id AND m.t = p.t
    WHERE m.t >= %(since)s AND m.t < %(until)s AND p.t >= %(since)s AND p.t < %(until)s
    ORDER BY m.icao, p.t
"""

_VELOCITIES_SQL = """
    SELECT m.icao, v.t, v.gs_kt, v.track_deg, v.vrate_fpm
    FROM velocities v
    JOIN messages m ON m.message_id = v.message_id AND m.t = v.t
    WHERE m.t >= %(since)s AND m.t < %(until)s AND v.t >= %(since)s AND v.t < %(until)s
    ORDER BY m.icao, v.t
"""


def _f(v: object) -> float | None:
    return None if v is None else float(v)  # type: ignore[arg-type]


def load_segments(conn: psycopg.Connection[Any], since: datetime, until: datetime) -> list[Segment]:
    """Every aircraft's track segments with positions in ``[since, until)``."""
    params = {"since": since, "until": until}
    fixes: dict[str, list[Fix]] = defaultdict(list)
    for icao, t, lat, lon, alt, ground in conn.execute(_POSITIONS_SQL, params):
        fixes[icao].append(Fix(t.timestamp(), float(lat), float(lon), _f(alt), ground))
    vels: dict[str, list[Vel]] = defaultdict(list)
    for icao, t, gs, track, vrate in conn.execute(_VELOCITIES_SQL, params):
        vels[icao].append(Vel(t.timestamp(), _f(gs), _f(track), _f(vrate)))
    out: list[Segment] = []
    for icao in sorted(fixes):
        out.extend(split(icao, fixes[icao], vels.get(icao, [])))
    return out
