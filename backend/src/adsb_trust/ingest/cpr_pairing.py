"""Global CPR position decoding from even/odd frame pairs, with no plausibility filter.

Detectors need to see impossible positions, so nothing here rejects a position for being
far away or too fast. Pairs older than the window are not used.

Surface positions (aircraft on the ground) repeat every 90 degrees, so they also need a
reference point within 45 NM of the aircraft. Without one they stay unresolved.

Sources:
    CPR global decoding: J. Sun, "The 1090 Megahertz Riddle", 2nd ed., 2021, chapter on
    airborne position, https://mode-s.org/decode/ ; implementation
    pyModeS.position.airborne_position_pair (pyModeS 3.7.0, GPL-3.0). The 10 s pair window
    follows the same book's guidance on pairing recent even/odd frames.
    Surface CPR: same book, chapter on surface position; implementation
    pyModeS.position.surface_position_pair. Surface pair window (50 s at 25 kt or less, 25 s
    when faster or unknown): FlightAware dump1090-fa, track.c updatePosition(), commit 465e063,
    https://github.com/flightaware/dump1090 (checked 2026-12-15). It is longer because a
    stopped aircraft sends its position only about every 5 s.
"""

from __future__ import annotations

from dataclasses import dataclass

from pyModeS.position import airborne_position_pair, resolve_surface_ref, surface_position_pair

PAIR_WINDOW_S = 10.0
SURFACE_WINDOW_S = 25.0
SURFACE_SLOW_WINDOW_S = 50.0
SURFACE_SLOW_KT = 25.0


@dataclass
class _Half:
    t: float
    lat: int
    lon: int


class CprPairer:
    def __init__(self, window_s: float = PAIR_WINDOW_S) -> None:
        self.window_s = window_s
        self._even: dict[str, _Half] = {}
        self._odd: dict[str, _Half] = {}

    def add(self, icao: str, t: float, fmt: int, lat: int, lon: int) -> tuple[float, float] | None:
        """Add one airborne CPR frame; return (lat, lon) if a fresh pair resolves."""
        half = _Half(t, lat, lon)
        (self._odd if fmt else self._even)[icao] = half
        even, odd = self._even.get(icao), self._odd.get(icao)
        if even is None or odd is None or abs(even.t - odd.t) > self.window_s:
            return None
        result = airborne_position_pair(
            even.lat, even.lon, odd.lat, odd.lon, even_is_newer=(fmt == 0)
        )
        if result is None:
            return None
        rlat, rlon = result
        if rlat is None or rlon is None:
            return None
        return float(rlat), float(rlon)


def parse_surface_ref(value: str) -> tuple[float, float]:
    """``LAT,LON`` or an ICAO airport code; ValueError if it is neither."""
    if "," in value:
        lat, lon = (float(x) for x in value.split(","))
    else:
        lat, lon = resolve_surface_ref(value.upper())
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("out of range")
    return float(lat), float(lon)


class SurfaceCprPairer:
    """Pairs surface frames. Kept apart from airborne ones: the two encodings do not mix."""

    def __init__(self, ref: tuple[float, float]) -> None:
        self.ref = ref
        self._even: dict[str, _Half] = {}
        self._odd: dict[str, _Half] = {}

    def add(
        self, icao: str, t: float, fmt: int, lat: int, lon: int, gs_kt: float | None
    ) -> tuple[float, float] | None:
        """Add one surface CPR frame; return (lat, lon) if a fresh pair resolves."""
        half = _Half(t, lat, lon)
        (self._odd if fmt else self._even)[icao] = half
        even, odd = self._even.get(icao), self._odd.get(icao)
        slow = gs_kt is not None and gs_kt <= SURFACE_SLOW_KT
        window = SURFACE_SLOW_WINDOW_S if slow else SURFACE_WINDOW_S
        if even is None or odd is None or abs(even.t - odd.t) > window:
            return None
        result = surface_position_pair(
            even.lat,
            even.lon,
            odd.lat,
            odd.lon,
            lat_ref=self.ref[0],
            lon_ref=self.ref[1],
            even_is_newer=(fmt == 0),
        )
        return None if result is None else (float(result[0]), float(result[1]))
