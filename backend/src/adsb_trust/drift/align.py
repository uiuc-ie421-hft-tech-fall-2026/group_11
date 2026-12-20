"""Line up receivers that do not share a clock, from messages that both of them decoded.

Two receivers (boxes) hear the same broadcasts. If box A has a message at sample ``a`` and box B
has the same bytes at sample ``b``, then ``b ≈ offset + ratio * a``: ``offset`` is where box A's
sample 0 falls in box B's file and ``ratio - 1`` is how fast B's sample clock runs, in parts per
million. Many such pairs give both by a straight-line fit.

Finding the pairs:

1. **First lock.** Aircraft repeat the same bytes, so one message can have several look-alikes in
   the other file. Over a short stretch the true pairs all have nearly the same ``b - a``, and the
   look-alikes do not, so the most common ``b - a`` (a histogram) is the offset.
2. **Afterwards**, each message is looked for near where the current fit puts it, within
   ``tolerance_us`` plus the most the clock could have run off since the last pair.
3. **The fit** is least squares, with pairs far from the line dropped and the line fitted again.
   Until the pairs cover a few seconds, only the offset is fitted (``ratio`` = 1); a short stretch
   cannot tell an offset from a rate.

Only the newest ``span_s`` of pairs is fitted, so a clock that changes slowly with temperature is
followed.

Lining up the samples fixes time, not phase: two boxes with their own oscillators keep turning in
phase relative to each other (see docs/clock-sync.md).

Sources:
    Synchronising receivers from transmissions they all hear, by fitting clock offset and skew:
    the multilateration approach in G. Galati, M. Leonardi and M. Tosti, "Multilateration (local
    and wide area) as a distributed sensor system: lower bounds of accuracy", EuRAD 2008, and the
    reference-transmitter sync used by MLAT networks (mutability/mlat-server,
    https://github.com/mutability/mlat-server, clocksync.py). Offset and skew by least squares
    over timestamp pairs: D. Mills, RFC 5905 (NTP), section 10. Dropping far-off points and fitting
    again: P. J. Huber, "Robust Statistics", Wiley, 1981 (iterative trimming); the limits here are
    our own.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass

import numpy as np

from adsb_trust.drift.decode import Heard
from adsb_trust.drift.streams import RATE_HZ


class ClockSyncError(ValueError):
    """The pairs do not give a clock (too few, or they disagree)."""


@dataclass(frozen=True)
class ClockFit:
    """``b = offset + ratio * a``, in samples."""

    offset: float
    ratio: float
    pairs: int
    rms_ns: float  # how far the pairs are from the line
    span_s: float  # how much of box A's time the pairs cover

    @property
    def offset_us(self) -> float:
        return self.offset / RATE_HZ * 1e6

    @property
    def ppm(self) -> float:
        return (self.ratio - 1) * 1e6

    def map(self, a: float) -> float:
        """Where sample ``a`` of box A is in box B."""
        return self.offset + self.ratio * a


@dataclass(frozen=True)
class AlignSettings:
    search_s: float = 1.0  # first lock: how far apart the two files may start
    max_ppm: float = 100.0  # most a sample clock can be off (Pluto crystal: about 25 ppm)
    tolerance_us: float = 20.0  # a pair is this close to where the fit puts it
    min_pairs: int = 10  # fewer: no fit, so the box is not measured yet
    min_span_s: float = 2.0  # shorter: offset only, ratio 1
    span_s: float = 120.0  # pairs older than this are no longer fitted
    outlier_ns: float = 200.0  # pairs this far from the line are dropped


def fit_clock(
    pairs: list[tuple[float, float]], min_span_s: float = 2.0, outlier_ns: float = 200.0
) -> ClockFit:
    """Least-squares line through (a, b) sample pairs, refitted without far-off pairs."""
    if len(pairs) < 2:
        raise ClockSyncError(f"{len(pairs)} pair(s): need at least 2")
    a = np.array([p[0] for p in pairs])
    b = np.array([p[1] for p in pairs])
    keep = np.ones(len(a), dtype=bool)
    limit = outlier_ns * 1e-9 * RATE_HZ
    offset, ratio = 0.0, 1.0
    for _ in range(4):
        x, y = a[keep], b[keep]
        span = (x.max() - x.min()) / RATE_HZ
        if span >= min_span_s:
            # centre a so the two numbers are fitted independently (a is in the millions)
            centre = float(x.mean())
            ratio, at_centre = np.polyfit(x - centre, y, 1)
            offset = float(at_centre - ratio * centre)
        else:
            ratio = 1.0
            offset = float(np.median(y - x))
        resid = b - (offset + ratio * a)
        spread = float(np.median(np.abs(resid[keep] - np.median(resid[keep]))))
        new = np.abs(resid) <= max(limit, 4 * 1.4826 * spread)
        if new.sum() < 2:
            raise ClockSyncError("the pairs do not lie on one line")
        if np.array_equal(new, keep):
            break
        keep = new
    resid = (b - (offset + ratio * a))[keep]
    return ClockFit(
        offset=offset,
        ratio=float(ratio),
        pairs=int(keep.sum()),
        rms_ns=float(np.sqrt(np.mean(resid**2))) / RATE_HZ * 1e9,
        span_s=float((a[keep].max() - a[keep].min()) / RATE_HZ),
    )


def first_lock(
    a: list[Heard], b: list[Heard], search_s: float, bin_us: float = 50.0
) -> list[tuple[float, float]]:
    """Pairs whose ``b - a`` is the most common one, from a short stretch of messages."""
    by_payload: dict[bytes, list[float]] = defaultdict(list)
    for h in b:
        by_payload[h.payload].append(h.sample)
    reach = search_s * RATE_HZ
    found = [
        (h.sample, s)
        for h in a
        for s in by_payload.get(h.payload, ())
        if abs(s - h.sample) <= reach
    ]
    if not found:
        return []
    diff = np.array([s - x for x, s in found])
    width = bin_us * 1e-6 * RATE_HZ
    bins = np.round(diff / width)
    values, counts = np.unique(bins, return_counts=True)
    best = values[np.argmax(counts)]
    near = np.abs(bins - best) <= 1  # the true offset may sit on a bin edge
    centre = float(np.median(diff[near]))
    tight = np.abs(diff - centre) <= width
    pairs: dict[float, tuple[float, float]] = {}
    for (x, s), ok in zip(found, tight, strict=True):
        if ok and (x not in pairs or abs(s - x - centre) < abs(pairs[x][1] - x - centre)):
            pairs[x] = (x, s)
    return sorted(pairs.values())


class ClockTracker:
    """Follows one box against the reference box while messages come in."""

    def __init__(self, settings: AlignSettings | None = None) -> None:
        self.cfg = settings or AlignSettings()
        self.fit: ClockFit | None = None
        self.pairs: deque[tuple[float, float]] = deque()
        self._a: deque[Heard] = deque()  # reference messages not paired yet
        self._b: dict[bytes, deque[float]] = defaultdict(deque)
        self._b_list: deque[Heard] = deque()  # the other box's messages, oldest first
        self._b_last = 0.0

    def add(self, a: list[Heard], b: list[Heard]) -> None:
        """New messages from the reference box (a) and from this box (b); refits when it can."""
        self._a.extend(a)
        for h in b:
            self._b[h.payload].append(h.sample)
            self._b_list.append(h)
            self._b_last = max(self._b_last, h.sample)
        if self.fit is None:
            self._lock()
        else:
            self._follow()
        self._forget()

    def _lock(self) -> None:
        if not self._a or not self._b_list:
            return
        start = self._a[0].sample
        stretch = [h for h in self._a if h.sample - start <= 0.25 * RATE_HZ]
        found = first_lock(stretch, list(self._b_list), self.cfg.search_s)
        if len(found) < 3:
            # not enough yet; give up on reference messages the other box can no longer match
            while self._a and self._b_last - self._a[0].sample > self.cfg.search_s * RATE_HZ:
                self._a.popleft()
            return
        self.pairs.extend(found)
        self._refit()
        self._a = deque(h for h in self._a if h.sample > found[-1][0])

    def _follow(self) -> None:
        assert self.fit is not None
        wait = self.cfg.tolerance_us * 1e-6 * RATE_HZ
        while self._a:
            h = self._a[0]
            guess = self.fit.map(h.sample)
            if guess > self._b_last - wait:
                break  # the other box may not have decoded it yet
            self._a.popleft()
            since = abs(h.sample - (self.pairs[-1][0] if self.pairs else h.sample))
            reach = wait + self.cfg.max_ppm * 1e-6 * since
            near = [s for s in self._b.get(h.payload, ()) if abs(s - guess) <= reach]
            if near:
                self.pairs.append((h.sample, min(near, key=lambda s: abs(s - guess))))
        self._refit()

    def _refit(self) -> None:
        if len(self.pairs) < max(2, min(self.cfg.min_pairs, 3)):
            return
        try:
            fit = fit_clock(list(self.pairs), self.cfg.min_span_s, self.cfg.outlier_ns)
        except ClockSyncError:
            return
        self.fit = fit

    def _forget(self) -> None:
        span = self.cfg.span_s * RATE_HZ
        if self.pairs:
            newest = self.pairs[-1][0]
            while self.pairs and newest - self.pairs[0][0] > span:
                self.pairs.popleft()
        keep = (self.cfg.search_s + 2 * self.cfg.tolerance_us * 1e-6) * RATE_HZ
        while self._b_list and self._b_last - self._b_list[0].sample > max(keep, 10 * RATE_HZ):
            old = self._b_list.popleft()
            q = self._b[old.payload]
            q.popleft()
            if not q:
                del self._b[old.payload]

    @property
    def ready(self) -> bool:
        """Enough pairs to trust the fit for measuring."""
        return self.fit is not None and self.fit.pairs >= self.cfg.min_pairs
