"""Aircraft that are completely stopped, found while the messages come in.

An aircraft is at rest from its first surface message that says speed zero (movement code 1) until
one that says otherwise, or an airborne position. Its reported positions must stay together. Because
a stop is only certain up to the last message that says so, other messages wait until the next
"still stopped" message confirms them, and are dropped if the aircraft turns out to have moved.

Sources:
    Surface movement field: J. Sun, "The 1090 Megahertz Riddle", 2nd ed., 2021, chapter on
    surface position, https://mode-s.org/decode/. Using fully stopped aircraft as reference
    points: Professor David Lariviere's suggestion, 2026-12-14. The thresholds are our own.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from adsb_trust.drift.measure import Message, type_code
from adsb_trust.ingest.cpr_pairing import SurfaceCprPairer

MAX_GAP_S = 120.0  # silent for longer: anything may have happened, so a new stop begins
M_PER_DEG = 111_195.0  # mean Earth radius 6371 km


@dataclass
class _Stop:
    number: int
    start: float
    last: float
    place: tuple[float, float] | None = None
    waiting: list[Message] = field(default_factory=list)


@dataclass(frozen=True)
class AtRest:
    """A message sent while its aircraft stood still."""

    message: Message
    stop: str  # names the aircraft and which of its stops
    place: tuple[float, float] | None = None  # where it stands (latitude, longitude)


class StopFinder:
    def __init__(self, location: tuple[float, float], min_stop_s: float, max_move_m: float) -> None:
        self.pairer = SurfaceCprPairer(location)
        self.min_stop_s, self.max_move_m = min_stop_s, max_move_m
        self._stops: dict[str, _Stop] = {}
        self._count: dict[str, int] = {}

    def add(self, m: Message) -> list[AtRest]:
        """Messages now known to have been sent at rest (often earlier ones)."""
        tc = type_code(m.payload)
        stop = self._stops.get(m.icao)
        if tc is None or not (5 <= tc <= 8):
            if tc is not None and 9 <= tc <= 22 and tc != 19:
                self._stops.pop(m.icao, None)
            elif stop is not None:
                stop.waiting.append(m)
            return []
        me = int.from_bytes(m.payload[4:11], "big")
        stopped = (me >> 44) & 0x7F == 1
        place = self.pairer.add(
            m.icao,
            m.t,
            (me >> 34) & 1,
            (me >> 17) & 0x1FFFF,
            me & 0x1FFFF,
            0.0 if stopped else None,
        )
        if not stopped:
            self._stops.pop(m.icao, None)
            return []
        if stop is None or m.t - stop.last > MAX_GAP_S or self._moved(stop, place):
            n = self._count[m.icao] = self._count.get(m.icao, 0) + 1
            stop = self._stops[m.icao] = _Stop(n, m.t, m.t)
        stop.place = stop.place or place
        stop.last = m.t
        stop.waiting.append(m)
        if m.t - stop.start < self.min_stop_s or stop.place is None:
            return []
        out = [AtRest(w, f"{m.icao}/{stop.number}", stop.place) for w in stop.waiting]
        stop.waiting = []
        return out

    def _moved(self, stop: _Stop, place: tuple[float, float] | None) -> bool:
        if place is None or stop.place is None:
            return False
        north = (place[0] - stop.place[0]) * M_PER_DEG
        east = (place[1] - stop.place[1]) * M_PER_DEG * math.cos(math.radians(place[0]))
        return math.hypot(north, east) > self.max_move_m
