"""Where an aircraft is seen from the antennas, and the phase difference that follows.

Positions are turned into a local east-north-up frame at the site on the WGS84 ellipsoid. That
frame is Cartesian, so distances in it are exact. Heights are taken as given: barometric altitude
is not height above the ellipsoid (it differs by the weather and the geoid, tens to hundreds of
metres), which moves an aircraft 50 km away by well under a degree in elevation.

A wave from unit direction ``u`` reaches an antenna at ``r`` earlier by ``r.u / c``, so its phase
leads by ``360 * r.u / wavelength`` degrees. The phase of antenna 2 relative to antenna 1 is
therefore ``360 * (r2 - r1).u / wavelength`` plus a fixed offset from cables and electronics.

Sources:
    Coordinate conversions (WGS84, geodetic to ECEF to east-north-up and back) are Jatin's
    ``drift/geometry.py``, which cites its sources; this module only names them for the
    geometry package and adds the phase model.
    Phase difference of a plane wave across an array: H. L. Van Trees, "Optimum Array
    Processing", Wiley, 2002, chapter 2 (array manifold vector).
"""

from __future__ import annotations

import math

from adsb_trust.drift.geometry import (
    CARRIER_HZ,
    A,
    C,
    from_enu,
    to_ecef,
    to_enu,
)
from adsb_trust.drift.geometry import WAVELENGTH_M as WAVELENGTH_M

Vec = tuple[float, float, float]

A_M = A
C_M_S = C
FREQ_HZ = CARRIER_HZ
FT = 0.3048


def ecef(lat: float, lon: float, h_m: float) -> Vec:
    return to_ecef(lat, lon, h_m)


def enu(site: Vec, lat: float, lon: float, h_m: float) -> Vec:
    """East, north, up in metres from ``site`` (lat, lon, height in m) to the point."""
    return to_enu((lat, lon, h_m), site)


def unit(v: Vec) -> Vec:
    n = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return (v[0] / n, v[1] / n, v[2] / n)


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def wrap_deg(x: float) -> float:
    """The same angle in [-180, 180)."""
    return (x + 180.0) % 360.0 - 180.0


def phase_deg(baseline_m: Vec, direction: Vec, offset_deg: float = 0.0) -> float:
    """Expected phase of the second antenna relative to the first, wrapped to [-180, 180)."""
    return wrap_deg(360.0 * dot(baseline_m, direction) / WAVELENGTH_M + offset_deg)


def moved(site: Vec, east_m: float, north_m: float) -> Vec:
    """The point ``east_m`` and ``north_m`` from ``site`` in its east-north-up frame."""
    return from_enu((east_m, north_m, 0.0), site)
