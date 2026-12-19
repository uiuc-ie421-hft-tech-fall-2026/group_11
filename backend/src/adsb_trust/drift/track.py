"""Turn measurements into drift: how far each stream has moved from its baseline.

``stopped_planes``: an aircraft at the gate does not move, so its phase, gain and time difference
between two antennas stay the same unless our equipment changes. Each aircraft has its own value
(it is in its own direction); a change that all of them share is drift.

For every time window and stream:

1. Average each aircraft's messages.
2. Subtract the aircraft's baseline, its average over its first ``baseline_s`` at rest.
3. The median over the aircraft is the drift. Aircraft far from the others are left out.

An aircraft that arrives later gets its baseline relative to the drift at that time, so the drift
carries on while aircraft come and go. That only holds while at least ``min_planes`` aircraft agree.
With fewer, the drift is reported with low confidence and no new aircraft join; if too few of the
earlier aircraft are left once enough are there again, the baseline starts again and ``since`` says
when. One aircraft alone can change because of a reflection, and must not carry the baseline.

To add a method, write a class with the two functions of ``Method`` and list it in ``METHODS``.
``solve_offsets`` (offsets.py) is the second one: each antenna's own time and phase offset.

Sources:
    Using fully stopped aircraft as fixed references: Professor David Lariviere's suggestion,
    2026-12-14. Averaging angles as unit vectors: K. V. Mardia and P. E. Jupp, "Directional
    Statistics", Wiley, 2000, chapter 2. Steps and limits are our own.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from statistics import median
from typing import Protocol

from adsb_trust.drift.config import DriftConfig, DriftConfigError
from adsb_trust.drift.measure import Difference, Message
from adsb_trust.drift.stops import StopFinder

GRACE_S = 15.0  # wait this long after a window for aircraft to confirm they are still at rest


@dataclass(frozen=True)
class Report:
    """Drift of one stream in one window. A value that is not known is None."""

    start: float
    end: float
    stream: str
    planes: int
    confidence: str  # "ok", "low" or "none"
    reason: str | None = None
    since: float | None = None  # start of the baseline
    phase_deg: float | None = None
    gain_db: float | None = None
    time_ns: float | None = None
    spread_deg: float | None = None  # median distance of the aircraft from the common phase
    left_out: tuple[str, ...] = ()
    alerts: tuple[str, ...] = ()


class Method(Protocol):
    def add(self, m: Message) -> list[Report]: ...

    def finish(self, seconds: float) -> list[Report]: ...


def wrap(deg: float) -> float:
    """Into -180..180."""
    return (deg + 180) % 360 - 180


@dataclass(frozen=True)
class _Value:
    phase: float
    gain: float
    time: float

    def minus(self, o: _Value) -> _Value:
        return _Value(self.phase - o.phase, self.gain - o.gain, self.time - o.time)


def average(ds: list[Difference]) -> _Value:
    x = sum(math.cos(math.radians(d.phase_deg)) for d in ds)
    y = sum(math.sin(math.radians(d.phase_deg)) for d in ds)
    return _Value(
        math.degrees(math.atan2(y, x)),
        median(d.gain_db for d in ds),
        median(d.time_ns for d in ds),
    )


@dataclass
class _Baseline:
    began: float
    value: _Value
    windows: int = 1

    def include(self, v: _Value) -> None:
        self.windows += 1
        k = 1 / self.windows
        old = self.value
        self.value = _Value(
            old.phase + k * wrap(v.phase - old.phase),
            old.gain + k * (v.gain - old.gain),
            old.time + k * (v.time - old.time),
        )


@dataclass
class _Stream:
    baselines: dict[str, _Baseline] = field(default_factory=dict)
    drift: _Value = _Value(0.0, 0.0, 0.0)
    since: float | None = None
    disagreed: bool = False  # in the previous window


class StoppedPlanes:
    def __init__(self, cfg: DriftConfig) -> None:
        self.cfg = cfg.settings
        self.finder = StopFinder(cfg.location, self.cfg.min_stop_s, self.cfg.max_move_m)
        self.streams = {s.name: _Stream() for s in cfg.others}
        self.next = 0  # number of the first window not reported yet
        # window -> stream -> stop -> its measurements
        self.held: dict[int, dict[str, dict[str, list[Difference]]]] = {}

    def add(self, m: Message) -> list[Report]:
        out = []
        while m.t >= (self.next + 1) * self.cfg.window_s + GRACE_S:
            out += self._close()
        for r in self.finder.add(m):
            w = int(r.message.t // self.cfg.window_s)
            if w < self.next:
                continue  # confirmed too late to count
            for name, d in r.message.differences.items():
                if d.coherence >= self.cfg.min_coherence:
                    held = self.held.setdefault(w, defaultdict(lambda: defaultdict(list)))
                    held[name][r.stop].append(d)
        return out

    def finish(self, seconds: float) -> list[Report]:
        out = []
        while self.next * self.cfg.window_s < seconds:
            out += self._close()
        return out

    def _close(self) -> list[Report]:
        w, self.next = self.next, self.next + 1
        held = self.held.pop(w, {})
        out = []
        for name, stream in self.streams.items():
            values = {
                stop: average(ds)
                for stop, ds in sorted(held.get(name, {}).items())
                if len(ds) >= self.cfg.min_messages
            }
            out.append(self._report(w * self.cfg.window_s, name, stream, values))
        return out

    def _report(self, start: float, name: str, st: _Stream, values: dict[str, _Value]) -> Report:
        end = start + self.cfg.window_s
        if not values:
            return Report(start, end, name, 0, "none", "no usable stopped aircraft")
        known = {
            stop: v.minus(st.baselines[stop].value)
            for stop, v in values.items()
            if stop in st.baselines
        }
        need = self.cfg.min_planes
        if (
            not known
            or (len(known) < need <= len(values))
            or (st.disagreed and len(values) >= need)
        ):
            return self._start(start, end, name, st, values)
        # the turn since the last trusted window is taken to be less than half a circle
        last = st.drift.phase
        turned = {k: wrap(v.phase - last) for k, v in known.items()}
        middle = median(turned.values())
        near = [k for k in known if abs(turned[k] - middle) <= self.cfg.outlier_deg]
        reason = None
        left_out: tuple[str, ...] = ()
        st.disagreed = 2 * len(near) <= len(known)
        if st.disagreed:
            near, reason = list(known), "the aircraft disagree"
        else:
            left_out = tuple(k for k in known if k not in near)
            if len(near) < need:
                reason = f"only {len(near)} aircraft"
        middle = median(turned[k] for k in near)
        drift = _Value(
            last + middle,
            median(known[k].gain for k in near),
            median(known[k].time for k in near),
        )
        if reason is None:
            st.drift = drift
            for stop, v in values.items():
                mine = v.minus(drift)
                b = st.baselines.get(stop)
                if b is None:
                    st.baselines[stop] = _Baseline(start, mine)
                elif start - b.began < self.cfg.baseline_s and stop not in left_out:
                    b.include(mine)
        alerts = tuple(
            what
            for what, value, limit in (
                ("phase", drift.phase, self.cfg.alert_phase_deg),
                ("gain", drift.gain, self.cfg.alert_gain_db),
                ("time", drift.time, self.cfg.alert_time_ns),
            )
            if reason is None and abs(value) >= limit
        )
        return Report(
            start,
            end,
            name,
            len(near),
            "ok" if reason is None else "low",
            reason,
            st.since,
            drift.phase,
            drift.gain,
            drift.time,
            median(abs(turned[k] - middle) for k in near),
            left_out,
            alerts,
        )

    def _start(
        self, start: float, end: float, name: str, st: _Stream, values: dict[str, _Value]
    ) -> Report:
        reason = "baseline starts here"
        if st.since is not None:
            reason = "baseline starts again: too few aircraft link it to the earlier one"
        st.baselines = {stop: _Baseline(start, v) for stop, v in values.items()}
        st.drift, st.since, st.disagreed = _Value(0.0, 0.0, 0.0), start, False
        return Report(start, end, name, len(values), "low", reason, start, 0.0, 0.0, 0.0)


def _solve_offsets(cfg: DriftConfig) -> Method:
    from adsb_trust.drift.offsets import SolveOffsets  # it builds on this module

    return SolveOffsets(cfg)


METHODS: dict[str, Callable[[DriftConfig], Method]] = {
    "stopped_planes": StoppedPlanes,
    "solve_offsets": _solve_offsets,
}


def make_method(cfg: DriftConfig) -> Method:
    try:
        return METHODS[cfg.settings.method](cfg)
    except KeyError as e:
        raise DriftConfigError(
            f"[drift]: unknown method {cfg.settings.method!r}; have {', '.join(METHODS)}"
        ) from e
