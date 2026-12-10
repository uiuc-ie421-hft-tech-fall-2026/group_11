"""Received signal strength (RSSI) models for benign aircraft and for attackers.

One attacker transmitter on the ground cannot make its received power follow every
position it claims: power falls with distance from the transmitter, not from the claimed
aircraft. ``attacker_site`` models that; ``distance_consistent`` models an attacker who
knows the receiver and fakes the right power (tier T3); ``fixed`` is a naive constant.

Form: rssi = p0 - 10 * n * log10(range_km) + N(0, sigma), clipped to [-50, 0] dBFS.
Defaults (p0 = 12 dBFS, n = 2, sigma = 1.5 dB) are our assumption, chosen so 10-400 km
spans about -8 to -40 dBFS, close to test.txt's -36.1..-7.0 dBFS; a profile fit replaces
them when the receiver location is known.

Sources:
    Log-distance path loss: T. S. Rappaport, Wireless Communications, 2nd ed., ch. 4 [S10].
    RSSI-vs-distance as a location check: Strohmeier, Lenders, Martinovic, CPSS 2015 [S8];
    single attacker location: Ying et al., IEEE CNS 2019 [S9]. dBFS scale: dump1090-fa
    net_io.c (see CREDITS.md).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

MIN_DBFS = -50.0


@dataclass(frozen=True, slots=True)
class PathLoss:
    p0_dbfs: float = 12.0
    n: float = 2.0
    sigma_db: float = 1.5

    def mean(self, range_m: float) -> float:
        km = max(range_m / 1000.0, 0.1)
        return self.p0_dbfs - 10.0 * self.n * math.log10(km)

    def sample(self, range_m: float, rng: np.random.Generator, offset_db: float = 0.0) -> float:
        v = self.mean(range_m) + offset_db + float(rng.normal(0.0, self.sigma_db))
        return round(min(0.0, max(MIN_DBFS, v)), 1)


def fixed(value_dbfs: float) -> float:
    return round(min(0.0, max(MIN_DBFS, value_dbfs)), 1)
