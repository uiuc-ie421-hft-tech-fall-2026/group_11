"""One aircraft's stored positions and velocities, and what was known at a given time.

ADS-B sends position and velocity in separate messages. They are kept apart here, each in time
order, and every lookup takes the newest one *at or before* a time: a method must never see a
message from after the moment it predicts from.

A track is split into segments where the next position is more than ``max_gap_s`` later, or
further away than ``max_speed_kt`` allows: a replayed recording that starts again, or a bad
position. Nothing is predicted or interpolated across a split.

Sources:
    Separate airborne position and velocity messages (type codes 9-18 and 19): J. Sun, "The 1090
    Megahertz Riddle", 2nd ed., TU Delft OPEN Publishing, 2021. The split limits
    (60 s, 1200 kt) are our own, the same as the globe's trails (web/public/history.js).
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from adsb_trust.predict.geo import to_local

KT = 1852.0 / 3600.0  # metres per second in one knot (1 NM = 1852 m, exact)
FT = 0.3048  # metres in one foot (exact)


@dataclass(frozen=True, slots=True)
class Fix:
    """A stored position. Unknown altitude or ground state is None."""

    t: float
    lat: float
    lon: float
    alt_ft: float | None = None
    ground: bool | None = None


@dataclass(frozen=True, slots=True)
class Vel:
    """A stored velocity message. Any part may be unknown."""

    t: float
    gs_kt: float | None = None
    track_deg: float | None = None
    vrate_fpm: float | None = None


@dataclass
class Segment:
    """Part of one aircraft's track without a gap or a jump."""

    icao: str
    fixes: list[Fix]
    vels: list[Vel] = field(default_factory=list)
    _fix_t: list[float] = field(init=False, repr=False)
    _vel_t: list[float] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._fix_t = [f.t for f in self.fixes]
        self._vel_t = [v.t for v in self.vels]

    @property
    def start(self) -> float:
        return self.fixes[0].t

    @property
    def end(self) -> float:
        return self.fixes[-1].t

    def fix_index(self, t: float) -> int:
        """Index of the newest position at or before ``t``; -1 if there is none."""
        return bisect.bisect_right(self._fix_t, t) - 1

    def vel_index(self, t: float) -> int:
        """Index of the newest velocity message at or before ``t``; -1 if there is none."""
        return bisect.bisect_right(self._vel_t, t) - 1

    def last_fix(self, t: float, max_age_s: float) -> Fix | None:
        """The newest position at or before ``t``, if it is at most ``max_age_s`` old."""
        i = self.fix_index(t)
        if i < 0 or t - self.fixes[i].t > max_age_s:
            return None
        return self.fixes[i]

    def last_vel(self, t: float, max_age_s: float) -> Vel | None:
        """The newest velocity at or before ``t`` with speed and track, at most ``max_age_s``
        old."""
        i = self.vel_index(t)
        while i >= 0 and t - self.vels[i].t <= max_age_s:
            v = self.vels[i]
            if v.gs_kt is not None and v.track_deg is not None:
                return v
            i -= 1
        return None

    def recent_vels(self, t: float, window_s: float) -> list[Vel]:
        """Velocity messages with speed and track in ``[t - window_s, t]``, oldest first."""
        hi = self.vel_index(t) + 1
        lo = bisect.bisect_left(self._vel_t, t - window_s)
        return [v for v in self.vels[lo:hi] if v.gs_kt is not None and v.track_deg is not None]

    def truth(self, t: float, max_gap_s: float) -> Fix | None:
        """Where the aircraft was at ``t``: interpolated between the positions around it, if they
        are at most ``max_gap_s`` apart. Altitude only if both have one."""
        i = self.fix_index(t)
        if i < 0:
            return None
        a = self.fixes[i]
        if a.t == t:
            return a
        if i + 1 >= len(self.fixes):
            return None
        b = self.fixes[i + 1]
        if b.t - a.t > max_gap_s:
            return None
        w = (t - a.t) / (b.t - a.t)
        alt = None if a.alt_ft is None or b.alt_ft is None else a.alt_ft + w * (b.alt_ft - a.alt_ft)
        dlon = (b.lon - a.lon + 180.0) % 360.0 - 180.0
        return Fix(t, a.lat + w * (b.lat - a.lat), a.lon + w * dlon, alt, a.ground)


def turn_rate(vels: Sequence[Vel], min_span_s: float = 4.0) -> float | None:
    """Turn rate in degrees per second: least-squares slope of the track over time, with the
    track unwrapped across north. None with fewer than 3 messages or under ``min_span_s``."""
    if len(vels) < 3 or vels[-1].t - vels[0].t < min_span_s:
        return None
    ts = [v.t for v in vels]
    track = [float(vels[0].track_deg or 0.0)]
    for prev, cur in zip(vels, vels[1:], strict=False):
        step = (float(cur.track_deg or 0.0) - float(prev.track_deg or 0.0) + 180.0) % 360.0 - 180.0
        track.append(track[-1] + step)
    mt = sum(ts) / len(ts)
    my = sum(track) / len(track)
    sxx = sum((x - mt) ** 2 for x in ts)
    return sum((x - mt) * (y - my) for x, y in zip(ts, track, strict=True)) / sxx


def split(
    icao: str,
    fixes: Iterable[Fix],
    vels: Iterable[Vel],
    *,
    max_gap_s: float = 60.0,
    max_speed_kt: float = 1200.0,
) -> list[Segment]:
    """Split one aircraft's positions into segments; each gets the velocities in its time span."""
    groups: list[list[Fix]] = []
    for f in sorted(fixes, key=lambda f: f.t):
        if groups:
            p = groups[-1][-1]
            dt = f.t - p.t
            east, north = to_local(p.lat, p.lon, f.lat, f.lon)
            dist = math.hypot(east, north)
            if dt <= max_gap_s and dist <= max_speed_kt * KT * max(dt, 1.0):
                groups[-1].append(f)
                continue
        groups.append([f])
    vs = sorted(vels, key=lambda v: v.t)
    vt = [v.t for v in vs]
    out = []
    for g in groups:
        if len(g) < 2:
            continue
        lo = bisect.bisect_left(vt, g[0].t)
        hi = bisect.bisect_right(vt, g[-1].t)
        out.append(Segment(icao, g, vs[lo:hi]))
    return out
