"""Kinematic flight paths made of legs (straight, turn, climb/descent), sampled at any time.

The path is integrated once on a fixed time grid (great-circle steps on a sphere) and then
linearly interpolated, so ``state_at`` is fast and continuous across leg boundaries.

Sources:
    Standard-rate turn = 3 deg/s: SKYbrary "Standard Rate Turn"; FAA Airplane Flying
    Handbook FAA-H-8083-3C [S12]. Great-circle stepping: E. Williams, Aviation
    Formulary [S20] (via spoof_suite.geo). Airliner climb/descent rates up to about
    4,000 ft/min are our assumption (02-CONTEXT.md D-34).
"""

from __future__ import annotations

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass

from spoof_suite.geo import KT_MS, destination

STANDARD_RATE_DEG_S = 3.0


@dataclass(frozen=True, slots=True)
class Leg:
    """Fly for duration_s, turning at turn_rate_deg_s (+ right), climbing at vrate_fpm,
    and changing ground speed at accel_kt_s."""

    duration_s: float
    turn_rate_deg_s: float = 0.0
    vrate_fpm: float = 0.0
    accel_kt_s: float = 0.0


@dataclass(frozen=True, slots=True)
class State:
    t: float
    lat: float
    lon: float
    alt_ft: float
    gs_kt: float
    track_deg: float
    vrate_fpm: float


class Trajectory:
    def __init__(
        self,
        *,
        t0: float,
        lat: float,
        lon: float,
        alt_ft: float,
        gs_kt: float,
        track_deg: float,
        legs: Sequence[Leg],
        step_s: float = 1.0,
        min_gs_kt: float = 60.0,
    ) -> None:
        self.t0 = t0
        self.legs = tuple(legs)
        self.step_s = step_s
        states = [State(t0, lat, lon, alt_ft, gs_kt, track_deg % 360.0, 0.0)]
        t, la, lo, alt, gs, trk = t0, lat, lon, alt_ft, gs_kt, track_deg % 360.0
        for leg in self.legs:
            remaining = leg.duration_s
            while remaining > 1e-9:
                dt = min(step_s, remaining)
                mid_trk = trk + leg.turn_rate_deg_s * dt / 2
                mid_gs = max(min_gs_kt, gs + leg.accel_kt_s * dt / 2)
                la, lo = destination(la, lo, mid_trk, mid_gs * KT_MS * dt)
                trk = (trk + leg.turn_rate_deg_s * dt) % 360.0
                gs = max(min_gs_kt, gs + leg.accel_kt_s * dt)
                alt = max(0.0, alt + leg.vrate_fpm * dt / 60.0)
                t += dt
                remaining -= dt
                vr = leg.vrate_fpm if alt > 0 else 0.0
                states.append(State(t, la, lo, alt, gs, trk, vr))
        self._states = states
        self._times = [s.t for s in states]

    @property
    def t_end(self) -> float:
        return self._times[-1]

    def state_at(self, t: float) -> State:
        if t <= self._times[0]:
            return self._states[0]
        if t >= self._times[-1]:
            return self._states[-1]
        i = bisect.bisect_right(self._times, t) - 1
        a, b = self._states[i], self._states[i + 1]
        f = (t - a.t) / (b.t - a.t)
        dtrk = ((b.track_deg - a.track_deg + 540.0) % 360.0) - 180.0
        dlon = ((b.lon - a.lon + 540.0) % 360.0) - 180.0
        return State(
            t=t,
            lat=a.lat + f * (b.lat - a.lat),
            lon=((a.lon + f * dlon + 540.0) % 360.0) - 180.0,
            alt_ft=a.alt_ft + f * (b.alt_ft - a.alt_ft),
            gs_kt=a.gs_kt + f * (b.gs_kt - a.gs_kt),
            track_deg=(a.track_deg + f * dtrk) % 360.0,
            vrate_fpm=b.vrate_fpm,
        )


def turn_legs(delta_deg: float, rate_deg_s: float = STANDARD_RATE_DEG_S) -> Leg:
    """One leg that turns by delta_deg (sign = direction) at the given rate."""
    rate = math.copysign(abs(rate_deg_s), delta_deg)
    return Leg(duration_s=abs(delta_deg) / abs(rate_deg_s), turn_rate_deg_s=rate)
