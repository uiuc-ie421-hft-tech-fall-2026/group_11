"""Global CPR position decoding from even/odd frame pairs, with no plausibility filter.

Detectors need to see impossible positions, so nothing here rejects a position for being
far away or too fast. Pairs older than the window are not used.

Sources:
    CPR global decoding: J. Sun, "The 1090 Megahertz Riddle", 2nd ed., 2021, chapter on
    airborne position, https://mode-s.org/decode/ ; implementation
    pyModeS.position.airborne_position_pair (pyModeS 3.7.0, GPL-3.0). The 10 s pair window
    follows the same book's guidance on pairing recent even/odd frames.
"""

from __future__ import annotations

from dataclasses import dataclass

from pyModeS.position import airborne_position_pair

PAIR_WINDOW_S = 10.0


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
