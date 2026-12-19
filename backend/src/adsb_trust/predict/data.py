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
    WHERE {only}m.t >= %(since)s AND m.t < %(until)s AND p.t >= %(since)s AND p.t < %(until)s
    ORDER BY m.icao, p.t
"""

_VELOCITIES_SQL = """
    SELECT m.icao, v.t, v.gs_kt, v.track_deg, v.vrate_fpm
    FROM velocities v
    JOIN messages m ON m.message_id = v.message_id AND m.t = v.t
    WHERE {only}m.t >= %(since)s AND m.t < %(until)s AND v.t >= %(since)s AND v.t < %(until)s
    ORDER BY m.icao, v.t
"""


_TARGETS_SQL = """
    SELECT m.icao, x.t, x.selected_alt_ft, x.selected_heading_deg, m.raw_bytes
    FROM target_states x
    JOIN messages m ON m.message_id = x.message_id AND m.t = x.t
    WHERE {only}m.t >= %(since)s AND m.t < %(until)s AND x.t >= %(since)s AND x.t < %(until)s
    ORDER BY m.icao, x.t
"""


@lru_cache(maxsize=1 << 16)  # aircraft send the same target state many times
def _baro_hpa(raw: bytes) -> float | None:
    """The altimeter setting in a target state message, if it says one."""
    value = pyModeS.decode(raw.hex()).get("baro_pressure_setting")
    return float(value) if isinstance(value, int | float) and value > 0 else None


def target(t: float, alt: object, heading: object, raw: bytes | None) -> Target:
    """A target state with the selected altitude converted to pressure altitude; a selected
    altitude of 0 or less means none was sent.

    A selected heading of exactly 0 is taken as unknown. In the O'Hare recording, 9 of 102
    aircraft sending a heading sent only 0 (with the "valid" bit set) while flying steady tracks
    of 42 to 270 degrees, and a163f2 switched from 180 to 0 and flew on at 173 degrees for 17
    minutes: 0 means "not set" for them. Two others sent 0 while flying near north, so a real
    selection of north is lost; a wrong 0 would draw a turn to north that never happens."""
    baro = None if raw is None else _baro_hpa(bytes(raw))
    selected, hdg = _f(alt), _f(heading)
    hdg = None if hdg == 0.0 else hdg
    if selected is None or selected <= 0:
        return Target(t, None, hdg)
    return Target(t, level_ft(selected, baro), hdg, round(selected / 100.0) * 100.0)


def _f(v: object) -> float | None:
    return None if v is None else float(v)  # type: ignore[arg-type]


def load_segments(
    conn: psycopg.Connection[Any], since: datetime, until: datetime, icao: str | None = None
) -> list[Segment]:
    """Every aircraft's track segments with positions in ``[since, until)``, or only those of
    ``icao``."""
    params: dict[str, object] = {"since": since, "until": until, "icao": icao}
    only = "" if icao is None else "m.icao = %(icao)s AND "

    def rows(sql: str) -> Any:
        return conn.execute(sql.format(only=only), params)  # only: a fixed fragment, never input

    fixes: dict[str, list[Fix]] = defaultdict(list)
    for icao_, t, lat, lon, alt, ground in rows(_POSITIONS_SQL):
        fixes[icao_].append(Fix(t.timestamp(), float(lat), float(lon), _f(alt), ground))
    vels: dict[str, list[Vel]] = defaultdict(list)
    for icao_, t, gs, track, vrate in rows(_VELOCITIES_SQL):
        vels[icao_].append(Vel(t.timestamp(), _f(gs), _f(track), _f(vrate)))
    targets: dict[str, list[Target]] = defaultdict(list)
    for icao_, t, alt, heading, raw in rows(_TARGETS_SQL):
        targets[icao_].append(target(t.timestamp(), alt, heading, raw))
    out: list[Segment] = []
    for key in sorted(fixes):
        out.extend(split(key, fixes[key], vels.get(key, []), targets.get(key, [])))
    return out
