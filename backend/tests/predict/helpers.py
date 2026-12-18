"""Synthetic flights with an exactly known path. Addresses are made up (DE00xx)."""

from __future__ import annotations

import math
import random

from adsb_trust.predict.geo import to_geo
from adsb_trust.predict.track import KT, Fix, Segment, Target, Vel

T0 = 1_797_550_000.0  # 2026-12-17 23:26:40 UTC, a multiple of 10 s


def fly(
    *,
    icao: str = "de0001",
    seconds: float = 300.0,
    speed_kt: float = 250.0,
    track_deg: float = 45.0,
    turn_deg_s: float = 0.0,
    turn_for_s: float | None = None,
    vrate_fpm: float = 0.0,
    level_at_ft: float | None = None,
    accel_kt_s: float = 0.0,
    alt_ft: float | None = 10_000.0,
    ground: bool = False,
    pos_dt: float = 0.5,
    vel_offset: float = 0.25,
    noise_m: float = 0.0,
    seed: int = 1,
    start: tuple[float, float] = (41.98, -87.9),
) -> tuple[list[Fix], list[Vel]]:
    """Positions every ``pos_dt`` s and a velocity ``vel_offset`` s after each, along a circle of
    constant speed and turn rate (a straight line when ``turn_deg_s`` is 0). With ``turn_for_s``
    (a multiple of 0.25 s) the turn ends after that long and the flight goes on straight. The climb
    or descent stops at ``level_at_ft``; the speed changes by ``accel_kt_s`` (straight flights)."""
    rng = random.Random(seed)

    def speed_at(t: float) -> float:
        return (speed_kt + accel_kt_s * (t - T0)) * KT

    def alt_at(t: float) -> float | None:
        if alt_ft is None:
            return None
        alt = alt_ft + vrate_fpm * (t - T0) / 60.0
        if level_at_ft is not None:
            alt = min(alt, level_at_ft) if vrate_fpm > 0 else max(alt, level_at_ft)
        return alt

    omega = math.radians(turn_deg_s)
    lat, lon = start
    t_prev = T0
    fixes: list[Fix] = []
    vels: list[Vel] = []
    n = int(seconds / pos_dt) + 1
    events = sorted(
        [(T0 + k * pos_dt, 0) for k in range(n)]
        + [(T0 + k * pos_dt + vel_offset, 1) for k in range(n - 1)]
    )
    end = math.inf if turn_for_s is None else T0 + turn_for_s

    def track_at(t: float) -> float:
        return math.radians(track_deg) + omega * (min(t, end) - T0)

    for t, kind in events:
        theta = track_at(t_prev)
        dt = t - t_prev
        speed = speed_at(t_prev + dt / 2)
        turning = abs(omega) >= 1e-12 and t_prev < end
        if not turning:
            east, north = speed * math.sin(theta) * dt, speed * math.cos(theta) * dt
        else:
            r = speed / omega
            east = r * (math.cos(theta) - math.cos(theta + omega * dt))
            north = r * (math.sin(theta + omega * dt) - math.sin(theta))
        lat, lon = to_geo(lat, lon, east, north)
        t_prev = t
        alt = alt_at(t)
        if kind == 0:
            if noise_m:
                lat_n, lon_n = to_geo(lat, lon, rng.gauss(0, noise_m), rng.gauss(0, noise_m))
            else:
                lat_n, lon_n = lat, lon
            fixes.append(Fix(t, lat_n, lon_n, alt, ground))
        else:
            heading = math.degrees(track_at(t)) % 360.0
            climbing = level_at_ft is None or alt != level_at_ft
            gs = speed_at(t) / KT
            vels.append(Vel(t, gs, heading, vrate_fpm if climbing else 0.0))
    return fixes, vels


def targets(
    seconds: float, alt_ft: float | None, heading_deg: float | None, every: float = 1.25
) -> list[Target]:
    """Target state messages every ``every`` s (already as pressure altitude)."""
    return [Target(T0 + k * every, alt_ft, heading_deg) for k in range(int(seconds / every) + 1)]


def segment(targets: list[Target] | None = None, **kw: object) -> Segment:
    icao = str(kw.pop("icao", "de0001"))
    fixes, vels = fly(icao=icao, **kw)  # type: ignore[arg-type]
    return Segment(icao, fixes, vels, targets or [])
