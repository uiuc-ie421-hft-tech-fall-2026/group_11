"""Spherical-earth geodesy: distance, bearing, destination point, local east/north offsets.

A sphere is accurate to about 0.5% against WGS84, which is far below what the simulator and
the plausibility checks need (research/STACK.md: "use numpy haversine + local ENU").

Sources:
    E. Williams, "Aviation Formulary V1.47", https://edwilliams.org/avform147.htm
    (great-circle distance, course between points, point at a distance and course) [S20].
    Mean earth radius 6371008.8 m: IUGG mean radius R1 (Moritz, "Geodetic Reference
    System 1980", Bulletin Geodesique 54, 1980).
"""

from __future__ import annotations

import math

EARTH_RADIUS_M = 6_371_008.8
NM_M = 1852.0
KT_MS = NM_M / 3600.0
FT_M = 0.3048


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial great-circle course from point 1 to point 2, degrees in [0, 360)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    b = math.degrees(math.atan2(y, x)) % 360.0
    return 0.0 if b >= 360.0 else b


def destination(lat: float, lon: float, bearing: float, dist_m: float) -> tuple[float, float]:
    """Point reached from (lat, lon) after dist_m along an initial course of bearing degrees."""
    d = dist_m / EARTH_RADIUS_M
    b = math.radians(bearing)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(
        math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2)
    )
    return math.degrees(p2), (math.degrees(l2) + 540.0) % 360.0 - 180.0


def enu_offset(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    """East and north metres of (lat, lon) from (lat0, lon0) on a local tangent plane."""
    n = math.radians(lat - lat0) * EARTH_RADIUS_M
    dlon = (lon - lon0 + 540.0) % 360.0 - 180.0
    e = math.radians(dlon) * EARTH_RADIUS_M * math.cos(math.radians(lat0))
    return e, n


def enu_to_latlon(lat0: float, lon0: float, e: float, n: float) -> tuple[float, float]:
    """Inverse of enu_offset."""
    lat = lat0 + math.degrees(n / EARTH_RADIUS_M)
    lon = lon0 + math.degrees(e / (EARTH_RADIUS_M * math.cos(math.radians(lat0))))
    return lat, (lon + 540.0) % 360.0 - 180.0
