"""Per aircraft: do its recent signals come from the direction it claims?

The residual of a message is its measured phase minus the phase expected from the claimed
position. For an honest aircraft the residuals cluster around zero; for a signal from somewhere
else they do not. The score is the mean of cos(residual) over the last ``window_s`` seconds (the
past only): near 1 when they cluster at zero, near 0 when they are spread, negative when they
cluster elsewhere. That is the statistic of the V-test (a test of uniformity against a known
mean direction).

An aircraft is ``consistent`` with a score of at least ``min_score``, ``inconsistent`` below, and
``unknown`` with fewer than ``min_messages`` or a claimed position nearer than ``min_range_km``:
near and low aircraft did not match their direction well enough on our recording to judge them.

``luck`` is the V-test's chance that a transmitter elsewhere (residuals spread evenly) scores at
least as high: P(Z >= score * sqrt(2 n)). It treats the messages as independent. A fake far away
changes its direction slowly, so its residual stays nearly constant over a window and counts as
much less than n messages: ``luck`` is then too small. The evaluation (``evaluate.py``) measures
the real rates.

Sources:
    V-test: K. V. Mardia and P. E. Jupp, "Directional Statistics", Wiley, 2000;
    D. Durand and J. A. Greenwood, J. Geology 66(3), 1958. Checking a claimed position against
    the measured angle of arrival: Strohmeier, Lenders, Martinovic, "Lightweight location
    verification in air traffic surveillance networks", CPSS 2015. Settings are chosen from data
    (``evaluate.py``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from adsb_trust.direction.model import Floats


@dataclass(frozen=True)
class Settings:
    window_s: float = 60.0
    min_score: float = 0.3
    min_messages: int = 10
    min_range_km: float = 20.0


@dataclass(frozen=True)
class Verdict:
    state: str  # "consistent", "inconsistent" or "unknown"
    messages: int
    score: float | None  # mean cos(residual)
    luck: float | None  # V-test: chance a transmitter elsewhere scores at least this


def luck(n: int, score: float) -> float:
    """P(Z >= score * sqrt(2 n)), Z standard normal."""
    return 0.5 * math.erfc(score * math.sqrt(2 * n) / math.sqrt(2))


def verdict(residual_deg: Floats, range_km: Floats, s: Settings) -> Verdict:
    """From one aircraft's messages in the window: residuals and claimed distances."""
    n = len(residual_deg)
    if n == 0:
        return Verdict("unknown", 0, None, None)
    score = float(np.mean(np.cos(np.radians(residual_deg))))
    if n < s.min_messages or float(np.median(range_km)) < s.min_range_km:
        return Verdict("unknown", n, score, None)
    state = "consistent" if score >= s.min_score else "inconsistent"
    return Verdict(state, n, score, luck(n, score))


def window(t: Floats, at: float, window_s: float) -> slice:
    """Messages in (at - window_s, at] of a time-sorted array."""
    lo = int(np.searchsorted(t, at - window_s, side="right"))
    hi = int(np.searchsorted(t, at, side="right"))
    return slice(lo, hi)
