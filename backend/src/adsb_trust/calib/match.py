"""Line up two captures whose clocks have nothing in common, then pair up their messages.

1. Vote: for messages with identical bytes, every "time at B minus time at A" is a candidate
   offset. The true offset is the one many messages agree on.
2. Line: the offset grows steadily because one clock runs faster. A straight line is fitted with
   RANSAC, which ignores wrong pairs.
3. Pair: each message at A is matched with the same bytes at B nearest the predicted time.

A parked aircraft repeats identical messages, so bytes alone do not identify a transmission;
steps 1 and 2 are what make step 3 safe.

Sources:
    RANSAC: M. A. Fischler and R. C. Bolles, "Random Sample Consensus", Comm. ACM 24(6), 1981.
    Synchronising receivers from messages they both hear is the usual approach in ADS-B
    multilateration, e.g. M. Strohmeier et al., "Bringing up OpenSky", IPSN 2014. The vote and
    the limits below are our own.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from adsb_trust.calib.geo import Vec
from adsb_trust.calib.inputs import CalibError, Capture

MAX_PPM = 50.0  # largest rate difference between two receivers we look for
TOLERANCE_S = 500e-6  # path difference (300 us = 90 km) plus clock wander
MAX_CANDIDATES = 2_000_000
MIN_AGREE = 10


@dataclass(frozen=True)
class Alignment:
    """Time at B = time at A + offset + rate * time at A."""

    offset_s: float
    rate: float
    agree: int


Groups = dict[bytes, NDArray[np.int64]]


def _groups(c: Capture) -> Groups:
    by: dict[bytes, list[int]] = defaultdict(list)
    for i, p in enumerate(c.payloads):
        by[p].append(i)
    return {p: np.array(ix) for p, ix in by.items()}


def _candidates(a: Capture, b: Capture, ga: Groups, gb: Groups) -> tuple[Vec, Vec]:
    """Times at A and B-minus-A differences, rarest messages first."""
    common = sorted((len(ga[p]) * len(gb[p]), p) for p in ga.keys() & gb.keys() if p[0] >> 3 == 17)
    times, diffs, total = [], [], 0
    for n, p in common:
        total += n
        if total > MAX_CANDIDATES:
            break
        ta, tb = a.t[ga[p]], b.t[gb[p]]
        times.append(np.repeat(ta, len(tb)))
        diffs.append((tb[None, :] - ta[:, None]).ravel())
    if not times:
        raise CalibError("the two captures have no messages in common")
    return np.concatenate(times), np.concatenate(diffs)


def align(a: Capture, b: Capture) -> Alignment:
    return _align(a, b, _groups(a), _groups(b))


def _align(a: Capture, b: Capture, ga: Groups, gb: Groups) -> Alignment:
    t, d = _candidates(a, b, ga, gb)
    width = 2e-3 + MAX_PPM * 1e-6 * min(float(np.ptp(a.t)), float(np.ptp(b.t)))
    s = np.sort(d)
    count = np.searchsorted(s, s + width, side="right") - np.arange(len(s))
    k = int(np.argmax(count))
    rivals = count[np.abs(s - s[k]) > 2 * width]
    if count[k] < MIN_AGREE or (len(rivals) and count[k] < 1.5 * rivals.max()):
        raise CalibError(
            f"cannot line up the clocks: best offset has {int(count[k])} agreeing messages, "
            f"next best {int(rivals.max()) if len(rivals) else 0}"
        )
    near = (d >= s[k]) & (d <= s[k] + width)
    t, d = t[near], d[near]
    rng = np.random.default_rng(0)
    best = np.zeros(len(t), dtype=bool)
    for _ in range(500):
        i, j = rng.integers(0, len(t), 2)
        if abs(t[i] - t[j]) < 0.2 * np.ptp(t) or t[i] == t[j]:
            continue
        rate = (d[j] - d[i]) / (t[j] - t[i])
        if abs(rate) > 2 * MAX_PPM * 1e-6:
            continue
        ok = np.abs(d - d[i] - rate * (t - t[i])) < TOLERANCE_S / 2
        if ok.sum() > best.sum():
            best = ok
    if best.sum() < MIN_AGREE:
        raise CalibError(f"only {int(best.sum())} messages agree on one clock offset and rate")
    mid = float(t[best].mean())
    rate, at_mid = np.polyfit(t[best] - mid, d[best], 1)
    return Alignment(float(at_mid - rate * mid), float(rate), int(best.sum()))


@dataclass(frozen=True)
class Matches:
    """Pairs of the same transmission. ``lag`` is B minus A after removing the alignment."""

    alignment: Alignment
    index_a: NDArray[np.int64]
    lag: Vec


def match(a: Capture, b: Capture) -> Matches:
    ga, gb = _groups(a), _groups(b)
    al = _align(a, b, ga, gb)
    index, lag = [], []
    for p, ia in ga.items():
        if p not in gb:
            continue
        tb = b.t[gb[p]]
        want = a.t[ia] + al.offset_s + al.rate * a.t[ia]
        hi = np.clip(np.searchsorted(tb, want), 1, max(len(tb) - 1, 1))
        lo = hi - 1
        hi = np.minimum(hi, len(tb) - 1)
        pick = np.where(np.abs(tb[hi] - want) < np.abs(tb[lo] - want), hi, lo)
        miss = tb[pick] - want
        ok = np.abs(miss) < TOLERANCE_S
        index.append(ia[ok])
        lag.append(miss[ok])
    ix = np.concatenate(index)
    order = np.argsort(ix, kind="stable")
    return Matches(al, ix[order], np.concatenate(lag)[order])
