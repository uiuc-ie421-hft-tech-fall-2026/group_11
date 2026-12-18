"""Predictors: given one aircraft's track up to a moment, where is it some seconds later?

Every method answers for many anchor times and horizons at once and returns None where it cannot
answer (no recent position or velocity). It may only use messages at or before the anchor; a
test cuts the track off at the anchor and checks that no answer changes.

- ``last_position``: the aircraft does not move. The floor any method must beat.
- ``dead_reckoning``: straight line at the last speed, track and climb rate. This is what Group
  5's collision cones assume (``web/public/atc_collision_tracker.js``, Kaan Yigit, Jonathan Wang,
  Maison Wu, Bartu Koksal, Spring 2025).
- ``turn_rate``: the same along a circle, the turn rate from the last ``turn_window_s`` of tracks
  (constant turn rate and velocity).
- ``turn_decay``: the turn rate fades out with a time constant, since real turns end; small
  rates are treated as noise.
- ``intent``: ``turn_decay`` plus what the autopilot is set to: climbs and descents stop at the
  selected altitude, a turn already going on stops at the selected heading, and the speed follows
  its recent trend (each part can be switched off).
- ``kalman``: a constant-velocity Kalman filter over positions and velocities, one per axis (east,
  north, up), run forward through the track. It also gives a 1-sigma spread per axis, so the report
  can say how often the truth was inside its 95 % ellipse.

To add a method, write a class with ``name`` and ``predict`` (see ``Method``) and list it in
``METHODS``.

Sources:
    Constant turn rate motion along a circle (the coordinated turn model): X. R. Li and V. P.
    Jilkov, "Survey of Maneuvering Target Tracking. Part I: Dynamic Models", IEEE Trans. Aerospace
    and Electronic Systems 39(4), 2003. Kalman filter with the discretised continuous
    white-noise acceleration model, Q = q [[dt^3/3, dt^2/2], [dt^2/2, dt]]: Y. Bar-Shalom, X. R. Li
    and T. Kirubarajan, "Estimation with Applications to Tracking and Navigation", Wiley, 2001,
    chapters 5 and 6. Splitting into independent axes holds because the model, the process noise
    and the measurement noise have no terms between axes. The noise values below
    are our own starting points (positions near NACp 8-9, velocities near NACv 2, altitude in 25 ft
    steps), not tuned.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from adsb_trust.predict.geo import to_geo, to_local
from adsb_trust.predict.track import KT, Fix, Segment, Vel, acceleration, turn_rate


@dataclass(frozen=True, slots=True)
class Prediction:
    """A predicted position; ``sigma_m``: 1-sigma spread east and north, if the method has one."""

    lat: float
    lon: float
    alt_ft: float | None = None
    sigma_m: tuple[float, float] | None = None


@dataclass(frozen=True)
class Limits:
    """How old the last position and velocity may be for a method to answer at all."""

    max_fix_age_s: float = 5.0
    max_vel_age_s: float = 10.0
    turn_window_s: float = 20.0
    max_turn_deg_s: float = 6.0


Grid = list[list[Prediction | None]]  # [anchor][horizon]


class Method(Protocol):
    name: str

    def predict(self, seg: Segment, anchors: Sequence[float], horizons: Sequence[float]) -> Grid:
        """Answers for every anchor (ascending) and horizon (seconds after the anchor)."""
        ...


def _move(fix: Fix, east: float, north: float, alt_ft: float | None) -> Prediction:
    lat, lon = to_geo(fix.lat, fix.lon, east, north)
    return Prediction(lat, lon, alt_ft)


def _climb(fix: Fix, vel: Vel, dt: float) -> float | None:
    if fix.alt_ft is None or vel.vrate_fpm is None:
        return None
    return fix.alt_ft + vel.vrate_fpm * dt / 60.0


class LastPosition:
    name = "last_position"

    def __init__(self, limits: Limits | None = None) -> None:
        self.limits = limits or Limits()

    def predict(self, seg: Segment, anchors: Sequence[float], horizons: Sequence[float]) -> Grid:
        out: Grid = []
        for a in anchors:
            fix = seg.last_fix(a, self.limits.max_fix_age_s)
            out.append(
                [None if fix is None else _move(fix, 0.0, 0.0, fix.alt_ft) for _ in horizons]
            )
        return out


class DeadReckoning:
    name = "dead_reckoning"

    def __init__(self, limits: Limits | None = None) -> None:
        self.limits = limits or Limits()

    def predict(self, seg: Segment, anchors: Sequence[float], horizons: Sequence[float]) -> Grid:
        out: Grid = []
        for a in anchors:
            fix = seg.last_fix(a, self.limits.max_fix_age_s)
            vel = seg.last_vel(a, self.limits.max_vel_age_s)
            if fix is None or vel is None:
                out.append([None] * len(horizons))
                continue
            speed = float(vel.gs_kt or 0.0) * KT
            theta = math.radians(float(vel.track_deg or 0.0))
            row: list[Prediction | None] = []
            for h in horizons:
                dt = a + h - fix.t
                row.append(
                    _move(
                        fix,
                        speed * math.sin(theta) * dt,
                        speed * math.cos(theta) * dt,
                        _climb(fix, vel, dt),
                    )
                )
            out.append(row)
        return out


class TurnRate:
    name = "turn_rate"

    def __init__(self, limits: Limits | None = None) -> None:
        self.limits = limits or Limits()

    def predict(self, seg: Segment, anchors: Sequence[float], horizons: Sequence[float]) -> Grid:
        lim = self.limits
        out: Grid = []
        for a in anchors:
            fix = seg.last_fix(a, lim.max_fix_age_s)
            vel = seg.last_vel(a, lim.max_vel_age_s)
            if fix is None or vel is None:
                out.append([None] * len(horizons))
                continue
            rate = turn_rate(seg.recent_vels(a, lim.turn_window_s)) or 0.0
            rate = max(-lim.max_turn_deg_s, min(lim.max_turn_deg_s, rate))
            omega = math.radians(rate)
            speed = float(vel.gs_kt or 0.0) * KT
            # the track at the time of the position, not of the velocity message
            theta = math.radians(float(vel.track_deg or 0.0)) + omega * (fix.t - vel.t)
            row: list[Prediction | None] = []
            for h in horizons:
                dt = a + h - fix.t
                if abs(omega) < 1e-6:
                    east, north = speed * math.sin(theta) * dt, speed * math.cos(theta) * dt
                else:
                    r = speed / omega
                    east = r * (math.cos(theta) - math.cos(theta + omega * dt))
                    north = r * (math.sin(theta + omega * dt) - math.sin(theta))
                row.append(_move(fix, east, north, _climb(fix, vel, dt)))
            out.append(row)
        return out


class TurnDecay:
    """The turn rate fades out: omega(s) = omega0 exp(-s / decay_s), so the aircraft turns at
    most omega0 * decay_s more and then flies straight. Rates under ``deadband_deg_s`` are taken
    as noise in the track (straight flight).

    The defaults were chosen on the aircraft with an odd address in 15 minutes of the O'Hare
    recording (lowest median error 60 s ahead, then lowest 95th percentile, over decay 5-60 s and
    dead band 0-1 deg/s) and checked on those with an even address; see
    .planning/phases/15-position-prediction/15-02-SUMMARY.md."""

    name = "turn_decay"

    def __init__(
        self,
        limits: Limits | None = None,
        decay_s: float = 5.0,
        deadband_deg_s: float = 0.5,
        step_s: float = 0.5,
    ) -> None:
        self.limits = limits or Limits()
        self.decay_s, self.deadband, self.step_s = decay_s, deadband_deg_s, step_s

    def predict(self, seg: Segment, anchors: Sequence[float], horizons: Sequence[float]) -> Grid:
        lim = self.limits
        out: Grid = []
        for a in anchors:
            fix = seg.last_fix(a, lim.max_fix_age_s)
            vel = seg.last_vel(a, lim.max_vel_age_s)
            if fix is None or vel is None:
                out.append([None] * len(horizons))
                continue
            rate = turn_rate(seg.recent_vels(a, lim.turn_window_s)) or 0.0
            rate = max(-lim.max_turn_deg_s, min(lim.max_turn_deg_s, rate))
            if abs(rate) < self.deadband:
                rate = 0.0
            omega = math.radians(rate)
            speed = float(vel.gs_kt or 0.0) * KT
            theta0 = math.radians(float(vel.track_deg or 0.0)) + omega * (fix.t - vel.t)
            # midpoint rule along the path, stopping at each horizon on the way
            moved: dict[float, tuple[float, float]] = {}
            s = east = north = 0.0
            for target in sorted({a + h - fix.t for h in horizons}):
                while s < target:
                    ds = min(self.step_s, target - s)
                    mid = s + ds / 2
                    theta = theta0 + omega * self.decay_s * (1.0 - math.exp(-mid / self.decay_s))
                    east += speed * math.sin(theta) * ds
                    north += speed * math.cos(theta) * ds
                    s += ds
                moved[target] = (east, north)
            row: list[Prediction | None] = []
            for h in horizons:
                dt = a + h - fix.t
                row.append(_move(fix, *moved[dt], _climb(fix, vel, dt)))
            out.append(row)
        return out


class Intent:
    """See the module docstring. A selected heading only ends a turn that is already going on
    towards it (the aircraft do not send whether the autopilot follows it), and the drift between
    heading and track is not known, so the turn may stop a few degrees early or late."""

    name = "intent"

    def __init__(
        self,
        limits: Limits | None = None,
        *,
        altitude: bool = True,
        heading: bool = True,
        speed: bool = True,
        decay_s: float = 5.0,
        deadband_deg_s: float = 0.5,
        accel_decay_s: float = 10.0,
        max_accel_kt_s: float = 3.0,
        max_target_age_s: float = 10.0,
        step_s: float = 0.5,
    ) -> None:
        self.limits = limits or Limits()
        self.altitude, self.heading, self.speed = altitude, heading, speed
        self.decay_s, self.deadband = decay_s, deadband_deg_s
        self.accel_decay_s, self.max_accel = accel_decay_s, max_accel_kt_s
        self.max_target_age_s, self.step_s = max_target_age_s, step_s

    def _turn_end(self, theta0_deg: float, rate: float, target: float | None) -> float | None:
        """Seconds until a turn at ``rate`` reaches the selected heading, if it lies ahead."""
        if not self.heading or target is None or rate == 0.0:
            return None
        left = (target - theta0_deg + 180.0) % 360.0 - 180.0  # (-180, 180]
        if left * rate <= 0:
            return None
        return left / rate

    def _alt(self, fix: Fix, vel: Vel, level: float | None, dt: float) -> float | None:
        alt = _climb(fix, vel, dt)
        if alt is None or fix.alt_ft is None or level is None or not self.altitude:
            return alt
        rate = vel.vrate_fpm or 0.0
        if rate > 0 and level > fix.alt_ft:
            return min(alt, level)
        if rate < 0 and level < fix.alt_ft:
            return max(alt, level)
        return alt

    def predict(self, seg: Segment, anchors: Sequence[float], horizons: Sequence[float]) -> Grid:
        lim = self.limits
        out: Grid = []
        for a in anchors:
            fix = seg.last_fix(a, lim.max_fix_age_s)
            vel = seg.last_vel(a, lim.max_vel_age_s)
            if fix is None or vel is None:
                out.append([None] * len(horizons))
                continue
            recent = seg.recent_vels(a, lim.turn_window_s)
            target = seg.last_target(a, self.max_target_age_s)
            rate = turn_rate(recent) or 0.0
            rate = max(-lim.max_turn_deg_s, min(lim.max_turn_deg_s, rate))
            if abs(rate) < self.deadband:
                rate = 0.0
            accel = (acceleration(recent) or 0.0) if self.speed else 0.0
            accel = max(-self.max_accel, min(self.max_accel, accel)) * KT  # m/s^2
            theta0_deg = float(vel.track_deg or 0.0) + rate * (fix.t - vel.t)
            turn_end = self._turn_end(
                theta0_deg, rate, None if target is None else target.heading_deg
            )
            theta0, omega = math.radians(theta0_deg), math.radians(rate)
            v0 = float(vel.gs_kt or 0.0) * KT + accel * (fix.t - vel.t)
            tau, tau_v = self.decay_s, self.accel_decay_s

            moved: dict[float, tuple[float, float]] = {}
            s = east = north = 0.0
            for goal in sorted({a + h - fix.t for h in horizons}):
                while s < goal:
                    ds = min(self.step_s, goal - s)
                    mid = s + ds / 2
                    if turn_end is not None:
                        theta = theta0 + omega * min(mid, turn_end)
                    else:
                        theta = theta0 + omega * tau * (1.0 - math.exp(-mid / tau))
                    speed = max(0.0, v0 + accel * tau_v * (1.0 - math.exp(-mid / tau_v)))
                    east += speed * math.sin(theta) * ds
                    north += speed * math.cos(theta) * ds
                    s += ds
                moved[goal] = (east, north)
            level = None if target is None else target.alt_ft
            row: list[Prediction | None] = []
            for h in horizons:
                dt = a + h - fix.t
                row.append(_move(fix, *moved[dt], self._alt(fix, vel, level, dt)))
            out.append(row)
        return out


@dataclass
class _Axis:
    """A 2-state (position, rate) Kalman filter along one axis."""

    x: float
    v: float
    p11: float
    p12: float
    p22: float
    t: float

    def advanced(self, t: float, q: float) -> tuple[float, float, float, float, float]:
        """(x, v, p11, p12, p22) predicted to time ``t``, without changing the filter."""
        dt = t - self.t
        x = self.x + self.v * dt
        p11 = self.p11 + 2 * dt * self.p12 + dt * dt * self.p22 + q * dt**3 / 3
        p12 = self.p12 + dt * self.p22 + q * dt**2 / 2
        p22 = self.p22 + q * dt
        return x, self.v, p11, p12, p22

    def step(self, t: float, q: float) -> None:
        if t > self.t:
            self.x, self.v, self.p11, self.p12, self.p22 = self.advanced(t, q)
            self.t = t

    def measure_x(self, z: float, r: float) -> None:
        s = self.p11 + r
        k1, k2 = self.p11 / s, self.p12 / s
        y = z - self.x
        self.x += k1 * y
        self.v += k2 * y
        self.p11, self.p12, self.p22 = (
            (1 - k1) * self.p11,
            (1 - k1) * self.p12,
            self.p22 - k2 * self.p12,
        )

    def measure_v(self, z: float, r: float) -> None:
        s = self.p22 + r
        k1, k2 = self.p12 / s, self.p22 / s
        y = z - self.v
        self.x += k1 * y
        self.v += k2 * y
        self.p11, self.p12, self.p22 = (
            self.p11 - k1 * self.p12,
            (1 - k2) * self.p12,
            (1 - k2) * self.p22,
        )


@dataclass(frozen=True)
class KalmanNoise:
    """Measurement spreads (1 sigma) and process noise; see the module docstring."""

    pos_m: float = 15.0
    vel_ms: float = 1.5
    q_h: float = 1.0  # m^2/s^3
    alt_ft: float = 15.0
    vrate_fts: float = 1.5
    q_v: float = 2.0  # ft^2/s^3
    start_vel_ms: float = 150.0  # spread of the speed before the first velocity message
    recentre_m: float = 5000.0


class Kalman:
    name = "kalman"

    def __init__(self, limits: Limits | None = None, noise: KalmanNoise | None = None) -> None:
        self.limits = limits or Limits()
        self.noise = noise or KalmanNoise()

    def predict(self, seg: Segment, anchors: Sequence[float], horizons: Sequence[float]) -> Grid:
        nz = self.noise
        events = sorted(
            [(f.t, 0, i) for i, f in enumerate(seg.fixes)]
            + [(v.t, 1, i) for i, v in enumerate(seg.vels)]
        )
        origin: tuple[float, float] | None = None
        east = north = up = None
        k = 0
        out: Grid = []
        for a in anchors:
            while k < len(events) and events[k][0] <= a:
                t, kind, i = events[k]
                k += 1
                if kind == 0:
                    f = seg.fixes[i]
                    if origin is None or east is None or north is None:
                        origin = (f.lat, f.lon)
                        start = (0.0, 0.0, nz.pos_m**2, 0.0, nz.start_vel_ms**2, t)
                        east, north = _Axis(*start), _Axis(*start)
                    else:
                        ze, zn = to_local(origin[0], origin[1], f.lat, f.lon)
                        for axis, z in ((east, ze), (north, zn)):
                            axis.step(t, nz.q_h)
                            axis.measure_x(z, nz.pos_m**2)
                        if math.hypot(east.x, north.x) > nz.recentre_m:
                            origin = to_geo(origin[0], origin[1], east.x, north.x)
                            east.x = north.x = 0.0
                    if f.alt_ft is not None:
                        if up is None:
                            up = _Axis(f.alt_ft, 0.0, nz.alt_ft**2, 0.0, 100.0**2, t)
                        else:
                            up.step(t, nz.q_v)
                            up.measure_x(f.alt_ft, nz.alt_ft**2)
                else:
                    v = seg.vels[i]
                    if (
                        east is not None
                        and north is not None
                        and v.gs_kt is not None
                        and v.track_deg is not None
                    ):
                        speed = v.gs_kt * KT
                        theta = math.radians(v.track_deg)
                        for axis, z in (
                            (east, speed * math.sin(theta)),
                            (north, speed * math.cos(theta)),
                        ):
                            axis.step(t, nz.q_h)
                            axis.measure_v(z, nz.vel_ms**2)
                    if up is not None and v.vrate_fpm is not None:
                        up.step(t, nz.q_v)
                        up.measure_v(v.vrate_fpm / 60.0, nz.vrate_fts**2)
            fresh = seg.last_fix(a, self.limits.max_fix_age_s) is not None and (
                seg.last_vel(a, self.limits.max_vel_age_s) is not None
            )
            if not fresh or origin is None or east is None or north is None:
                out.append([None] * len(horizons))
                continue
            row: list[Prediction | None] = []
            for h in horizons:
                xe, _, pe, _, _ = east.advanced(a + h, nz.q_h)
                xn, _, pn, _, _ = north.advanced(a + h, nz.q_h)
                lat, lon = to_geo(origin[0], origin[1], xe, xn)
                alt = None if up is None else up.advanced(a + h, nz.q_v)[0]
                row.append(Prediction(lat, lon, alt, (math.sqrt(pe), math.sqrt(pn))))
            out.append(row)
        return out


METHODS: dict[str, type[LastPosition | DeadReckoning | TurnRate | TurnDecay | Intent | Kalman]] = {
    m.name: m for m in (LastPosition, DeadReckoning, TurnRate, TurnDecay, Intent, Kalman)
}

__all__ = ["METHODS", "Grid", "Kalman", "KalmanNoise", "Limits", "Method", "Prediction"]
