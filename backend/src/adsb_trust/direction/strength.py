"""Is an aircraft as loud as its claimed distance allows?

Received power falls with distance: level = p0 - 10 * n * log10(range_km), plus a spread from
transmitter power, antenna patterns and fading. The line is fitted to the data (least squares,
then again without the points more than 2.5 spreads off, twice). An aircraft is flagged when the
median of its recent messages is more than ``max_excess_db`` above the line: a transmitter on the
ground near the antennas, claiming an aircraft far away, is too loud.

Sources:
    Log-distance path loss: T. S. Rappaport, "Wireless Communications", 2nd ed., 2002, chapter 4.
    Signal strength against claimed distance as a location check: Strohmeier, Lenders,
    Martinovic, CPSS 2015; same model in the parked suite (``SpoofingTestSuite/.../sim/rf.py``).
    The clipping rule (2.5 spreads, two rounds) is our own choice.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from adsb_trust.direction.model import Floats


@dataclass(frozen=True)
class PathLoss:
    p0_db: float  # level at 1 km
    exponent: float  # n
    spread_db: float

    def excess_db(self, range_km: Floats, level_db: Floats) -> Floats:
        out: Floats = level_db - (self.p0_db - 10 * self.exponent * np.log10(range_km))
        return out


def fit_path_loss(range_km: Floats, level_db: Floats, rounds: int = 2) -> PathLoss:
    ok = np.isfinite(level_db) & (range_km > 0)
    x, y = -10 * np.log10(range_km[ok]), level_db[ok]
    if len(x) < 3:
        raise ValueError("need at least 3 messages with a level to fit the path loss")
    keep = np.ones(len(x), dtype=bool)
    n, p0, spread = 2.0, 0.0, 0.0
    for _ in range(rounds + 1):
        n, p0 = np.polyfit(x[keep], y[keep], 1)
        res = y - (p0 + n * x)
        spread = float(np.std(res[keep]))
        keep = np.abs(res) <= 2.5 * spread
    return PathLoss(float(p0), float(n), spread)
