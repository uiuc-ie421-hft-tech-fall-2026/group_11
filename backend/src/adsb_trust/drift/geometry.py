"""Positions in metres: latitude, longitude and height turned into east, north and up.

Antennas are a few metres apart and parked aircraft a few hundred metres away, so their paths
differ by centimetres; at 1090 MHz a centimetre is 13 degrees of phase. A flat-Earth shortcut is
not good enough at that scale, so positions go through Earth-centred coordinates (ECEF) first and
are then turned into a local east-north-up frame around one point.

Sources:
    WGS84 ellipsoid (a = 6378137 m, f = 1/298.257223563): National Imagery and Mapping Agency,
    "Department of Defense World Geodetic System 1984", TR8350.2, 3rd ed., 2000. Geodetic to ECEF
    and ECEF to local east-north-up: J. A. Farrell, "Aided Navigation: GPS with High Rate
    Sensors", McGraw-Hill, 2008, section 2.3; the same formulas as pymap3d (geodetic2ecef,
    ecef2enu), https://github.com/geospace-code/pymap3d. Inverse by Bowring's method: B. R.
    Bowring, "Transformation from spatial to geographical coordinates", Survey Review 23(181),
    1976.
"""

from __future__ import annotations

import math

A = 6_378_137.0  # WGS84 semi-major axis, m
F = 1 / 298.257223563
E2 = F * (2 - F)  # first eccentricity squared
B = A * (1 - F)
C = 299_792_458.0  # speed of light, m/s
CARRIER_HZ = 1090e6
WAVELENGTH_M = C / CARRIER_HZ  # 0.275 m

Place = tuple[float, float, float]  # latitude and longitude in degrees, height in metres


def to_ecef(lat: float, lon: float, alt: float) -> Place:
    p, q = math.radians(lat), math.radians(lon)
    n = A / math.sqrt(1 - E2 * math.sin(p) ** 2)
    return (
        (n + alt) * math.cos(p) * math.cos(q),
        (n + alt) * math.cos(p) * math.sin(q),
        (n * (1 - E2) + alt) * math.sin(p),
    )


def to_enu(place: Place, origin: Place) -> Place:
    """``place`` as metres east, north and up of ``origin``."""
    x, y, z = to_ecef(*place)
    x0, y0, z0 = to_ecef(*origin)
    dx, dy, dz = x - x0, y - y0, z - z0
    p, q = math.radians(origin[0]), math.radians(origin[1])
    east = -math.sin(q) * dx + math.cos(q) * dy
    north = -math.sin(p) * math.cos(q) * dx - math.sin(p) * math.sin(q) * dy + math.cos(p) * dz
    up = math.cos(p) * math.cos(q) * dx + math.cos(p) * math.sin(q) * dy + math.sin(p) * dz
    return east, north, up


def from_enu(enu: Place, origin: Place) -> Place:
    """The latitude, longitude and height of a point ``enu`` metres from ``origin``."""
    east, north, up = enu
    p, q = math.radians(origin[0]), math.radians(origin[1])
    x0, y0, z0 = to_ecef(*origin)
    x = x0 - math.sin(q) * east - math.sin(p) * math.cos(q) * north + math.cos(p) * math.cos(q) * up
    y = y0 + math.cos(q) * east - math.sin(p) * math.sin(q) * north + math.cos(p) * math.sin(q) * up
    z = z0 + math.cos(p) * north + math.sin(p) * up
    lon = math.atan2(y, x)
    r = math.hypot(x, y)
    ep2 = (A**2 - B**2) / B**2
    theta = math.atan2(z * A, r * B)
    lat = math.atan2(z + ep2 * B * math.sin(theta) ** 3, r - E2 * A * math.cos(theta) ** 3)
    n = A / math.sqrt(1 - E2 * math.sin(lat) ** 2)
    alt = r / math.cos(lat) - n
    return math.degrees(lat), math.degrees(lon), alt


def distance(a: Place, b: Place) -> float:
    """Straight-line metres between two points given in the same east-north-up frame."""
    return math.dist(a, b)
