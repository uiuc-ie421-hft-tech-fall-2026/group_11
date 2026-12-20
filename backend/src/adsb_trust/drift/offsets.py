"""Each antenna's own time and phase offset, from aircraft parked at known places.

Every antenna path (antenna, cable, amplifier, receiver input) adds its own fixed delay and phase.
A parked aircraft sends its position, and the antennas' positions are known, so geometry says how
much earlier its signal should reach one antenna than the reference. What is measured beyond that
is the antenna's offset:

    measured time  = path difference / c            + tau      (ns)
    measured phase = -360 * path difference / lambda + phi      (degrees, mod 360)

``tau`` and ``phi`` are the same for every aircraft, so each parked aircraft gives one estimate of
them, and the estimates are combined:

1. Per aircraft: the mean time and the mean phase (as unit vectors) of its messages, weighted by
   ``messages * coherence**2``, so a well-heard aircraft counts more.
2. Per antenna: the weighted median time and the weighted median phase over the aircraft, then
   (once the far-off ones are out) the weighted means.
3. Aircraft far from that (``offset_outlier_ns``, ``outlier_deg``) are probably heard through a
   reflection and are left out; steps 2 and 3 are repeated until nothing changes.

A wrong antenna position (or a wrong ``ground_alt_m``) makes every aircraft's estimate wrong by a
different amount, so the aircraft disagree. The answer is then only "low", with the reason "check
the antenna positions", when most aircraft had to be left out, or when the aircraft's time estimates
are more than ``offset_max_spread_ns`` apart (median distance from the answer). A few aircraft can
agree by chance even then, so counting the ones kept is not enough.

Everything heard so far is used, so the answer gets steadier with time; the offsets are assumed not
to change meanwhile (the drift detector watches that). For a stream on another receiver the time
offset is not reported: clock sync lines that receiver up by arrival time, which takes in its delay
(docs/clock-sync.md). Its phase offset is reported, on the assumption that the receivers share a
10 MHz reference.

The report rows reuse the drift report: ``phase_deg`` and ``time_ns`` are the offsets from the
reference stream, ``spread_deg`` how far the aircraft are from the common phase, ``planes`` how
many aircraft were used and ``left_out`` which were not.

Sources:
    Using fully stopped aircraft as fixed references and weighted least squares for the antennas:
    Professor David Lariviere's suggestion (Discord, 2026-12-16). Weighted least squares and its
    robust forms (the weighted median, dropping far-off points and refitting): P. J. Huber,
    "Robust Statistics", Wiley, 1981. Phase from path length at a known wavelength (the
    narrowband model): T. S. Rappaport, "Wireless Communications", 2nd ed., 2002, chapter 4.
    Averaging angles as unit vectors: K. V. Mardia and P. E. Jupp, "Directional Statistics",
    Wiley, 2000, chapter 2. Positions in metres: ``geometry.py``.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from adsb_trust.drift.config import DriftConfig, DriftConfigError
from adsb_trust.drift.geometry import WAVELENGTH_M, C, Place, distance, to_enu
from adsb_trust.drift.measure import Message
from adsb_trust.drift.stops import StopFinder
from adsb_trust.drift.track import GRACE_S, Report, wrap


@dataclass
class _Heard:
    """One aircraft at rest as one antenna heard it, summed over its messages."""

    n: int = 0
    time: float = 0.0
    cos: float = 0.0
    sin: float = 0.0
    coherence: float = 0.0

    @property
    def weight(self) -> float:
        return self.n * (self.coherence / self.n) ** 2

    @property
    def mean_time(self) -> float:
        return self.time / self.n

    @property
    def mean_phase(self) -> float:
        return math.degrees(math.atan2(self.sin, self.cos))


@dataclass(frozen=True)
class Estimate:
    """What one parked aircraft says about one antenna's offset."""

    stop: str
    time_ns: float
    phase_deg: float
    weight: float


@dataclass(frozen=True)
class Offset:
    time_ns: float
    phase_deg: float
    used: tuple[str, ...]
    left_out: tuple[str, ...]
    spread_deg: float


def weighted_median(values: list[float], weights: list[float]) -> float:
    pairs = sorted(zip(values, weights, strict=True))
    half = sum(weights) / 2
    seen = 0.0
    for v, w in pairs:
        seen += w
        if seen >= half:
            return v
    return pairs[-1][0]


def circular_mean(degrees: list[float], weights: list[float]) -> float:
    x = sum(w * math.cos(math.radians(d)) for d, w in zip(degrees, weights, strict=True))
    y = sum(w * math.sin(math.radians(d)) for d, w in zip(degrees, weights, strict=True))
    return math.degrees(math.atan2(y, x))


def circular_median(degrees: list[float], weights: list[float]) -> float:
    """The value with the least weighted distance (around the circle) to all the others."""
    return min(
        degrees,
        key=lambda d: sum(w * abs(wrap(d - o)) for o, w in zip(degrees, weights, strict=True)),
    )


def solve(estimates: list[Estimate], outlier_ns: float, outlier_deg: float) -> Offset:
    """Robust weighted combination of the aircraft's estimates (steps 2 and 3 above).

    The first pass starts from medians, which one far-off aircraft cannot move; a mean would be
    pulled towards it, far enough that every aircraft looks far off.
    """
    if not estimates:
        raise ValueError("no aircraft")
    use = list(estimates)
    first = True
    for _ in range(10):
        tau = weighted_median([e.time_ns for e in use], [e.weight for e in use])
        mid = circular_median if first else circular_mean
        phi = mid([e.phase_deg for e in use], [e.weight for e in use])
        first = False
        near = [
            e
            for e in estimates
            if abs(e.time_ns - tau) <= outlier_ns and abs(wrap(e.phase_deg - phi)) <= outlier_deg
        ]
        if not near:
            near = use  # all disagree: keep what there was, the spread will show it
        if [e.stop for e in near] == [e.stop for e in use]:
            break
        use = near
    tau = sum(e.time_ns * e.weight for e in use) / sum(e.weight for e in use)
    phi = circular_mean([e.phase_deg for e in use], [e.weight for e in use])
    spread = sorted(abs(wrap(e.phase_deg - phi)) for e in use)[len(use) // 2]
    used = tuple(e.stop for e in use)
    return Offset(tau, phi, used, tuple(e.stop for e in estimates if e.stop not in used), spread)


class SolveOffsets:
    """``[drift] method = "solve_offsets"``: one report line per window and stream."""

    def __init__(self, cfg: DriftConfig) -> None:
        self.cfg = cfg.settings
        missing = [s.name for s in cfg.streams if s.position is None]
        if missing:
            raise DriftConfigError(f'method "solve_offsets" needs positions: {", ".join(missing)}')
        ref = next(s for s in cfg.streams if s.name == cfg.reference)
        assert ref.position is not None
        self.origin: Place = ref.position
        self.antennas = {
            s.name: to_enu(s.position, self.origin) for s in cfg.streams if s.position is not None
        }
        self.ref = cfg.reference
        self.home = ref.sync_group
        self.groups = {s.name: s.sync_group for s in cfg.streams}
        self.others = [s.name for s in cfg.others]
        self.finder = StopFinder(cfg.location, self.cfg.min_stop_s, self.cfg.max_move_m)
        self.heard: dict[str, dict[str, _Heard]] = {n: defaultdict(_Heard) for n in self.others}
        self.places: dict[str, Place] = {}
        self.next = 0

    def add(self, m: Message) -> list[Report]:
        out = []
        while m.t >= (self.next + 1) * self.cfg.window_s + GRACE_S:
            out += self._close()
        for r in self.finder.add(m):
            if r.place is None:
                continue
            if r.stop not in self.places:
                self.places[r.stop] = to_enu((*r.place, self.cfg.ground_alt_m), self.origin)
            for name, d in r.message.differences.items():
                if d.coherence < self.cfg.min_coherence or name not in self.heard:
                    continue
                h = self.heard[name][r.stop]
                h.n += 1
                h.time += d.time_ns
                h.cos += d.coherence * math.cos(math.radians(d.phase_deg))
                h.sin += d.coherence * math.sin(math.radians(d.phase_deg))
                h.coherence += d.coherence
        return out

    def finish(self, seconds: float) -> list[Report]:
        out = []
        while self.next * self.cfg.window_s < seconds:
            out += self._close()
        return out

    def estimates(self, name: str) -> list[Estimate]:
        """One per parked aircraft that this antenna heard often enough."""
        me, ref = self.antennas[name], self.antennas[self.ref]
        out = []
        for stop, h in sorted(self.heard[name].items()):
            if h.n < self.cfg.min_messages:
                continue
            place = self.places[stop]
            path = distance(place, me) - distance(place, ref)  # metres farther than the reference
            expect_ns = path / C * 1e9
            expect_deg = -360 * path / WAVELENGTH_M
            out.append(
                Estimate(stop, h.mean_time - expect_ns, wrap(h.mean_phase - expect_deg), h.weight)
            )
        return out

    def _close(self) -> list[Report]:
        w, self.next = self.next, self.next + 1
        start, end = w * self.cfg.window_s, (w + 1) * self.cfg.window_s
        return [self._report(start, end, name) for name in self.others]

    def _doubt(self, found: list[Estimate], o: Offset, same_clock: bool) -> str | None:
        """Why the answer is not to be trusted, or None."""
        if len(found) >= self.cfg.min_planes and len(o.left_out) >= len(o.used):
            return f"only {len(o.used)} of {len(found)} aircraft agree: check the antenna positions"
        if len(o.used) < self.cfg.min_planes:
            return f"only {len(o.used)} aircraft"
        apart = sorted(abs(e.time_ns - o.time_ns) for e in found)[len(found) // 2]
        if same_clock and apart > self.cfg.offset_max_spread_ns:
            return f"aircraft {apart:.1f} ns apart: check the antenna positions"
        return None

    def _report(self, start: float, end: float, name: str) -> Report:
        found = self.estimates(name)
        if not found:
            return Report(start, end, name, 0, "none", "no usable stopped aircraft")
        o = solve(found, self.cfg.offset_outlier_ns, self.cfg.outlier_deg)
        same_clock = self.groups[name] == self.home
        reason = self._doubt(found, o, same_clock)
        return Report(
            start,
            end,
            name,
            len(o.used),
            "ok" if reason is None else "low",
            reason,
            None,
            o.phase_deg,
            None,
            o.time_ns if same_clock else None,  # another receiver: taken in by clock sync
            o.spread_deg,
            o.left_out,
        )
