"""Read tracks from the database for ``evaluate``.

Positions and velocities are read in two queries and kept apart (see ``track``): matching each
position with the nearest velocity, as the API's track does for display, may take one from after
it, which a predictor must never see.

Target states come with the stored raw message: the altimeter setting in it is needed to turn
the selected altitude into the pressure altitude ADS-B reports, and the database does not keep it.

Sources:
    Queries on our own schema (docs/database.md). Decoding type code 29: pyModeS 3.7.0 (J. Sun et
    al., GPL-3.0), https://github.com/junzis/pyModeS.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from functools import lru_cache
from typing import Any

import psycopg
import pyModeS

from adsb_trust.predict.track import Fix, Segment, Target, Vel, level_ft, split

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


_TARGETS_SQL = """
    SELECT m.icao, x.t, x.selected_alt_ft, x.selected_heading_deg, m.raw_bytes
    FROM target_states x
    JOIN messages m ON m.message_id = x.message_id AND m.t = x.t
    WHERE m.t >= %(since)s AND m.t < %(until)s AND x.t >= %(since)s AND x.t < %(until)s
    ORDER BY m.icao, x.t
"""


@lru_cache(maxsize=1 << 16)  # aircraft send the same target state many times
def _baro_hpa(raw: bytes) -> float | None:
    """The altimeter setting in a target state message, if it says one."""
    value = pyModeS.decode(raw.hex()).get("baro_pressure_setting")
    return float(value) if isinstance(value, int | float) and value > 0 else None


def target(t: float, alt: object, heading: object, raw: bytes | None) -> Target:
    """A target state with the selected altitude converted to pressure altitude; a selected
    altitude of 0 or less means none was sent."""
    baro = None if raw is None else _baro_hpa(bytes(raw))
    selected = _f(alt)
    level = None if selected is None or selected <= 0 else level_ft(selected, baro)
    return Target(t, level, _f(heading))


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
    targets: dict[str, list[Target]] = defaultdict(list)
    for icao, t, alt, heading, raw in conn.execute(_TARGETS_SQL, params):
        targets[icao].append(target(t.timestamp(), alt, heading, raw))
    out: list[Segment] = []
    for icao in sorted(fixes):
        out.extend(split(icao, fixes[icao], vels.get(icao, []), targets.get(icao, [])))
    return out
