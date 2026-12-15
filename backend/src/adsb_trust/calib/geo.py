"""WGS84 positions, Earth-centred (ECEF) metres and local east/north/up (ENU) metres.

Sources:
    WGS84 constants and the geodetic-to-ECEF formula: NGA.STND.0036, "Department of Defense
    World Geodetic System 1984", 2014. ECEF to geodetic: the standard fixed-point iteration on
    latitude, as in B. Hofmann-Wellenhof et al., "GNSS", Springer, 2008, section 8.2.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray

Vec = NDArray[np.float64]

C_M_S = 299_792_458.0
_A = 6_378_137.0
_F = 1 / 298.257223563
_E2 = _F * (2 - _F)


def to_ecef(lat: float, lon: float, alt_m: float) -> Vec:
    p, q = math.radians(lat), math.radians(lon)
    n = _A / math.sqrt(1 - _E2 * math.sin(p) ** 2)
    return np.array(
        [
            (n + alt_m) * math.cos(p) * math.cos(q),
            (n + alt_m) * math.cos(p) * math.sin(q),
            (n * (1 - _E2) + alt_m) * math.sin(p),
        ]
    )


def to_geodetic(ecef: Vec) -> tuple[float, float, float]:
    """(lat, lon, height above the ellipsoid). For points near the ground, away from the poles."""
    x, y, z = (float(v) for v in ecef)
    r = math.hypot(x, y)
    lat = math.atan2(z, r * (1 - _E2))
    alt = 0.0
    for _ in range(10):
        n = _A / math.sqrt(1 - _E2 * math.sin(lat) ** 2)
        alt = r / math.cos(lat) - n
        lat = math.atan2(z, r * (1 - _E2 * n / (n + alt)))
    return math.degrees(lat), math.degrees(math.atan2(y, x)), alt


class LocalFrame:
    """East/north/up metres around an origin. Straight-line distances are exact, not flat-Earth."""

    def __init__(self, lat: float, lon: float, alt_m: float) -> None:
        self.origin = to_ecef(lat, lon, alt_m)
        p, q = math.radians(lat), math.radians(lon)
        self.rot: Vec = np.array(
            [
                [-math.sin(q), math.cos(q), 0.0],
                [-math.sin(p) * math.cos(q), -math.sin(p) * math.sin(q), math.cos(p)],
                [math.cos(p) * math.cos(q), math.cos(p) * math.sin(q), math.sin(p)],
            ]
        )

    def enu(self, lat: float, lon: float, alt_m: float) -> Vec:
        out: Vec = self.rot @ (to_ecef(lat, lon, alt_m) - self.origin)
        return out

    def geodetic(self, enu: Vec) -> tuple[float, float, float]:
        return to_geodetic(self.rot.T @ np.asarray(enu, dtype=float) + self.origin)
