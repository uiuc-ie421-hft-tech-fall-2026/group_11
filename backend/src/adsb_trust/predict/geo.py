"""A local frame: east and north in metres from a reference point.

Distances use the WGS 84 radii of curvature taken at the middle latitude of the two points ("mid-
latitude sailing"). A path at a constant true track (a rhumb line, which is what a constant
ADS-B track means) is then a straight line in the frame to well under a metre over the tens of
kilometres an aircraft flies in two minutes, wherever the reference point is.

Sources:
    WGS 84 ellipsoid (a = 6378137 m, f = 1/298.257223563) and the meridian and prime vertical
    radii of curvature: NIMA TR8350.2, "Department of Defense World Geodetic System 1984", 3rd
    ed., 2000. Mid-latitude sailing: N. Bowditch, "The American Practical Navigator", NGA Pub. 9,
    2019 ed., the sailings (mid-latitude sailing).
"""

from __future__ import annotations

import math

A = 6_378_137.0
F = 1 / 298.257223563
E2 = F * (2 - F)


def radii(lat_deg: float) -> tuple[float, float]:
    """Metres per radian north (meridian radius M) and east (N cos(lat)) at a latitude."""
    phi = math.radians(lat_deg)
    w = 1 - E2 * math.sin(phi) ** 2
    meridian = A * (1 - E2) / w**1.5
    prime_vertical = A / math.sqrt(w)
    return meridian, prime_vertical * math.cos(phi)


def _wrap(dlon: float) -> float:
    """Longitude difference in [-180, 180), so the frame works across the antimeridian."""
    return (dlon + 180.0) % 360.0 - 180.0


def to_local(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    """(east, north) in metres of (lat, lon) from the reference point (lat0, lon0)."""
    m_north, m_east = radii((lat0 + lat) / 2)
    return math.radians(_wrap(lon - lon0)) * m_east, math.radians(lat - lat0) * m_north


def to_geo(lat0: float, lon0: float, east: float, north: float) -> tuple[float, float]:
    """(lat, lon) of a point (east, north) metres from the reference point; inverse of
    ``to_local`` (the middle latitude is found by repeating three times)."""
    lat = lat0
    for _ in range(3):
        m_north, m_east = radii((lat0 + lat) / 2)
        lat = lat0 + math.degrees(north / m_north)
    return lat, _wrap(lon0 + math.degrees(east / m_east))
