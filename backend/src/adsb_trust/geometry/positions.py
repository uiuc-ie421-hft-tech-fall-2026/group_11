"""Where each aircraft was when it sent each message, as the aircraft itself reports it.

Position messages are decoded from even/odd CPR pairs (airborne and surface). Every other
message of the aircraft gets a position interpolated in time between the position just before and
the one just after, if those are close enough in time: 10 s in the air, 60 s on the ground (a
parked aircraft sends its position only about every 5 s and does not move). Otherwise it gets no
position. Messages wait for the next position, at most that long, so memory stays bounded.

The positions are claims: a spoofed aircraft claims a position too. Here they are used to fit the
antennas (Phase 16-02), which needs honest aircraft in the majority; the fit uses a robust loss.

Sources:
    Field layout of airborne (TC 9-18, 20-22) and surface (TC 5-8) positions: J. Sun, "The 1090
    Megahertz Riddle", 2nd ed., 2021, https://mode-s.org/decode/. CPR pairing: ``ingest/
    cpr_pairing.py`` (pyModeS 3.7.0). Altitude: ``pyModeS.decode``. Position about every 5 s
    when stopped on the surface: same book, surface position chapter. The gap limits are ours;
    10 s is the one used to score predictions (Phase 15).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pyModeS as pms

from adsb_trust.drift.measure import Message, type_code
from adsb_trust.ingest.cpr_pairing import CprPairer, SurfaceCprPairer

AIR_GAP_S = 10.0
GROUND_GAP_S = 60.0
SWEEP_S = 1.0


@dataclass(frozen=True)
class Fix:
    t: float
    lat: float
    lon: float
    alt_ft: float | None  # None on the ground and when not sent
    ground: bool


@dataclass(frozen=True)
class Located:
    message: Message
    fix: Fix | None  # None: no position close enough in time
    own: bool = False  # the position was decoded from this message


@dataclass
class _Aircraft:
    last: Fix | None = None
    pending: list[Message] = field(default_factory=list)


def between(a: Fix, b: Fix, t: float) -> Fix:
    """Straight-line interpolation in latitude, longitude and altitude."""
    w = 0.0 if b.t == a.t else (t - a.t) / (b.t - a.t)
    alt = None
    if a.alt_ft is not None and b.alt_ft is not None:
        alt = a.alt_ft + w * (b.alt_ft - a.alt_ft)
    return Fix(
        t, a.lat + w * (b.lat - a.lat), a.lon + w * (b.lon - a.lon), alt, a.ground and b.ground
    )


class Positioner:
    def __init__(
        self,
        location: tuple[float, float],
        air_gap_s: float = AIR_GAP_S,
        ground_gap_s: float = GROUND_GAP_S,
    ) -> None:
        self.air_gap_s, self.ground_gap_s = air_gap_s, ground_gap_s
        self._longest = max(air_gap_s, ground_gap_s)
        self._air = CprPairer()
        self._surface = SurfaceCprPairer(location)
        self._planes: dict[str, _Aircraft] = {}
        self._next_sweep = 0.0

    def add(self, m: Message) -> list[Located]:
        """Messages whose position is now settled: this one or earlier ones."""
        plane = self._planes.setdefault(m.icao, _Aircraft())
        out: list[Located] = []
        fix = self.decode(m)
        if fix is not None:
            if plane.last is not None:  # messages wait only after a first position
                out += [Located(p, self._fill(plane.last, fix, p.t)) for p in plane.pending]
            out.append(Located(m, fix, own=True))
            plane.last, plane.pending = fix, []
        elif plane.last is None or m.t - plane.last.t > self._longest:
            out.append(Located(m, None))  # no later position can be close enough to both
        else:
            plane.pending.append(m)
        if m.t >= self._next_sweep:
            self._next_sweep = m.t + SWEEP_S
            out += self._sweep(m.t)
        return out

    def finish(self) -> list[Located]:
        return self._sweep(float("inf"))

    def decode(self, m: Message) -> Fix | None:
        tc = type_code(m.payload)
        if tc is None:
            return None
        me = int.from_bytes(m.payload[4:11], "big")
        fmt, lat, lon = (me >> 34) & 1, (me >> 17) & 0x1FFFF, me & 0x1FFFF
        if 9 <= tc <= 18 or 20 <= tc <= 22:
            place = self._air.add(m.icao, m.t, fmt, lat, lon)
            if place is None:
                return None
            alt = pms.decode(m.payload.hex()).get("altitude")
            return Fix(m.t, *place, None if alt is None else float(alt), ground=False)
        if 5 <= tc <= 8:
            stopped = (me >> 44) & 0x7F == 1
            place = self._surface.add(m.icao, m.t, fmt, lat, lon, 0.0 if stopped else None)
            return None if place is None else Fix(m.t, *place, None, ground=True)
        return None

    def _fill(self, last: Fix, nxt: Fix, t: float) -> Fix | None:
        gap = self.ground_gap_s if last.ground and nxt.ground else self.air_gap_s
        return between(last, nxt, t) if nxt.t - last.t <= gap else None

    def _sweep(self, now: float) -> list[Located]:
        out: list[Located] = []
        for plane in self._planes.values():
            if plane.pending and plane.last is not None and now - plane.last.t > self._longest:
                out += [Located(p, None) for p in plane.pending]
                plane.pending = []
        return out
