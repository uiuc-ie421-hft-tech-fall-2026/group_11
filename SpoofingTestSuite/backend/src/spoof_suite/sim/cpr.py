"""Airborne CPR (Compact Position Reporting) quantization.

Real ADS-B positions are sent as 17-bit CPR values, so decoded positions sit on a grid of
about 5 m. Injected or simulated positions are passed through a real CPR encode and the
pyModeS decoder so they carry the same grid (a perfect float would be a giveaway).
Kept free of other simulator code so raw-frame injection (RAW-01) can reuse it.

Sources:
    J. Sun, The 1090 Megahertz Riddle, 2nd ed., chapter "Airborne position" (CPR
    encoding formulas, NZ = 15, 17-bit resolution) [S7]; pyModeS 3.7.0
    position.airborne_position_with_ref and cprNL [S19b].
"""

from __future__ import annotations

import math

from pyModeS.position import airborne_position_with_ref, cprNL

NZ = 15
NBITS = 1 << 17


def encode(lat: float, lon: float, fmt: int) -> tuple[int, int]:
    """CPR-encode a position; fmt 0 = even, 1 = odd. Returns (lat_cpr, lon_cpr)."""
    dlat = 360.0 / (4 * NZ - fmt)
    yz = math.floor(NBITS * (lat % dlat) / dlat + 0.5)
    rlat = dlat * (yz / NBITS + math.floor(lat / dlat))
    nl = cprNL(rlat)
    dlon = 360.0 / max(nl - fmt, 1)
    xz = math.floor(NBITS * (lon % dlon) / dlon + 0.5)
    return yz % NBITS, xz % NBITS


def decode_with_ref(
    fmt: int, lat_cpr: int, lon_cpr: int, ref_lat: float, ref_lon: float
) -> tuple[float, float]:
    lat, lon = airborne_position_with_ref(fmt, lat_cpr, lon_cpr, ref_lat, ref_lon)
    return float(lat), float(lon)


def quantize(lat: float, lon: float, fmt: int) -> tuple[float, float]:
    """The position a receiver would decode after this position went through CPR."""
    yz, xz = encode(lat, lon, fmt)
    return decode_with_ref(fmt, yz, xz, lat, lon)
