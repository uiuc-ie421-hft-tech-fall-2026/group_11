"""Model of dump1090-fa's position speed check, to tell which attacks a real receiver
would have filtered out before any detector saw them.

dump1090-fa accepts a new airborne position only if it lies within
``500 m + (elapsed + 1 s) * speed``, where speed is 4/3 of the known ground speed (or
TAS * 4/3, or IAS * 2, or a 600 kt guess), floored at 200 kt airborne. Surface positions
use a 100 m base and clamp speed to 20..150 kt. We only compute the verdict
(``passes_speed_gate``); scenarios stay post-receiver and nothing is dropped.

Sources:
    FlightAware dump1090-fa, track.c, speed_check(),
    https://github.com/flightaware/dump1090/blob/master/track.c (read 2026-12-10) [S11].
    Why it matters: .planning/research/PITFALLS.md Pitfall 7.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from spoof_suite.geo import haversine_m

KT_TO_MS = 1852.0 / 3600.0


def allowed_m(gs_kt: float | None, elapsed_s: float, *, surface: bool = False) -> float:
    speed = gs_kt if gs_kt is not None else (100.0 if surface else 600.0)
    speed = speed * 4.0 / 3.0
    speed = min(150.0, max(20.0, speed)) if surface else max(200.0, speed)
    base = 100.0 if surface else 500.0
    return base + (max(0.0, elapsed_s) + 1.0) * speed * KT_TO_MS


@dataclass(frozen=True, slots=True)
class Fix:
    t: float
    lat: float | None
    lon: float | None
    gs_kt: float | None
    flagged: bool


def passes(fixes: Iterable[Fix]) -> bool:
    """True if every position jump that touches a flagged message passes the check."""
    prev: Fix | None = None
    gs: float | None = None
    for f in fixes:
        if f.gs_kt is not None:
            gs = f.gs_kt
        if f.lat is None or f.lon is None:
            continue
        if prev is not None and (f.flagged or prev.flagged):
            assert prev.lat is not None and prev.lon is not None
            d = haversine_m(prev.lat, prev.lon, f.lat, f.lon)
            if d > allowed_m(gs, f.t - prev.t):
                return False
        prev = f
    return True
