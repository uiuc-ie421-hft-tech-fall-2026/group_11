"""Where an aircraft is seen from the antennas, and the phase difference that follows.

Positions are turned into a local east-north-up frame at the site on the WGS84 ellipsoid. That
frame is Cartesian, so distances in it are exact. Heights are taken as given: barometric altitude
is not height above the ellipsoid (it differs by the weather and the geoid, tens to hundreds of
metres), which moves an aircraft 50 km away by well under a degree in elevation.

A wave from unit direction ``u`` reaches an antenna at ``r`` earlier by ``r.u / c``, so its phase
leads by ``360 * r.u / wavelength`` degrees. The phase of antenna 2 relative to antenna 1 is
therefore ``360 * (r2 - r1).u / wavelength`` plus a fixed offset from cables and electronics.

Sources:
    WGS84 constants: NIMA TR8350.2, "Department of Defense World Geodetic System 1984", 3rd ed.,
    2000. Geodetic to ECEF to ENU: B. Hofmann-Wellenhof, H. Lichtenegger, E. Wasle, "GNSS -
    Global Navigation Satellite Systems", Springer, 2008; same formulas in
    https://en.wikipedia.org/wiki/Geographic_coordinate_conversion.
    Phase difference of a plane wave across an array: H. L. Van Trees, "Optimum Array
    Processing", Wiley, 2002, chapter 2 (array manifold vector).
"""

from __future__ import annotations

import math

Vec = tuple[float, float, float]

A_M = 6_378_137.0
F = 1 / 298.257223563
E2 = F * (2 - F)
C_M_S = 299_792_458.0
FREQ_HZ = 1090e6
WAVELENGTH_M = C_M_S / FREQ_HZ
FT = 0.3048


def ecef(lat: float, lon: float, h_m: float) -> Vec:
    p, lam = math.radians(lat), math.radians(lon)
    n = A_M / math.sqrt(1 - E2 * math.sin(p) ** 2)
    return (
        (n + h_m) * math.cos(p) * math.cos(lam),
        (n + h_m) * math.cos(p) * math.sin(lam),
        (n * (1 - E2) + h_m) * math.sin(p),
    )


def enu(site: Vec, lat: float, lon: float, h_m: float) -> Vec:
    """East, north, up in metres from ``site`` (lat, lon, height in m) to the point."""
    x0, y0, z0 = ecef(*site)
    x, y, z = ecef(lat, lon, h_m)
    dx, dy, dz = x - x0, y - y0, z - z0
    p, lam = math.radians(site[0]), math.radians(site[1])
    sp, cp, sl, cl = math.sin(p), math.cos(p), math.sin(lam), math.cos(lam)
    return (
        -sl * dx + cl * dy,
        -sp * cl * dx - sp * sl * dy + cp * dz,
        cp * cl * dx + cp * sl * dy + sp * dz,
    )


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
    """``site`` moved by a few kilometres at most (meridian and prime-vertical radii)."""
    p = math.radians(site[0])
    s2 = 1 - E2 * math.sin(p) ** 2
    m = A_M * (1 - E2) / s2**1.5
    n = A_M / math.sqrt(s2)
    return (
        site[0] + math.degrees(north_m / m),
        site[1] + math.degrees(east_m / (n * math.cos(p))),
        site[2],
    )
