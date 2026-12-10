"""Gradual drift: from onset, walks one field of a real aircraft a little further with
every message, so each step looks plausible (SCEN-06).

Fields: position (m/s along a bearing), altitude (ft per message), speed (kt per
message) or heading (deg per message). The "paper" preset uses +82 ft, +1.9 kt and
+1 deg per message.

Sources:
    Gradual attacks and the +82 ft / +1.9 kt / +1 deg per-message values: Ngamboe Mvogoe
    et al., arXiv:2510.08333, 2025 [S5]; "velocity drift" label in the Mendeley ADS-B
    Message Injection Attacks Dataset [S4]. Position drift below dump1090's speed gate:
    dump1090-fa track.c [S11], PITFALLS.md Pitfall 7.
"""

from __future__ import annotations

import math

from spoof_suite.geo import KT_MS, destination
from spoof_suite.injector.attacks.base import (
    Attack,
    AttackContext,
    AttackPart,
    Modification,
    host_round,
    obs_state,
    pick_target,
    register,
    requantize,
    rssi_function,
)
from spoof_suite.injector.specs import DriftSpec
from spoof_suite.labels.models import Magnitude, Scalar
from spoof_suite.sim.trajectory import State


@register
class DriftAttack(Attack):
    type = "drift"
    CITATIONS = ("S5", "S4")
    ORIGIN = (
        "A real aircraft's position, altitude, speed or heading is pushed a little further "
        "with each message, so every single step looks normal [S5]."
    )

    def apply(self, ctx: AttackContext) -> list[AttackPart]:
        spec = ctx.spec
        assert isinstance(spec, DriftSpec)
        target = pick_target(ctx, spec.target, after=ctx.onset, before=ctx.t_stop)
        msgs = [o for o in ctx.by_icao[target] if ctx.onset <= o.t <= ctx.t_stop]
        if not msgs:
            raise ValueError(f"{ctx.attack_id}: target has no messages after onset")
        t0 = msgs[0].t
        bearing = (
            spec.bearing_deg if spec.bearing_deg is not None else float(ctx.rng.uniform(0, 360))
        )
        rssi = rssi_function(spec.resolved_rf(), ctx)
        mods: list[Modification] = []
        k = 0
        last: State | None = None
        for o in msgs:
            vals: dict[str, Scalar] = {}
            offset: float | None = None
            if spec.field == "position":
                offset = spec.rate * (o.t - t0)
                if o.lat is not None and o.lon is not None:
                    lat, lon = destination(o.lat, o.lon, bearing, offset)
                    lat, lon = requantize(lat, lon, o, ctx)
                    vals.update(lat=lat, lon=lon)
                if spec.tier != "T0" and o.gs_kt is not None and o.track_deg is not None:
                    gs, trk = _add_velocity(o.gs_kt, o.track_deg, spec.rate / KT_MS, bearing)
                    vals.update(
                        gs_kt=host_round(gs, "gs_kt", ctx, 1),
                        track_deg=host_round(trk, "track_deg", ctx, 1) % 360.0,
                    )
            elif spec.field == "altitude" and o.alt_baro_ft is not None:
                k += 1
                offset = spec.rate * k
                vals["alt_baro_ft"] = int(round((o.alt_baro_ft + offset) / 25.0) * 25)
            elif spec.field == "speed" and o.gs_kt is not None:
                k += 1
                offset = spec.rate * k
                vals["gs_kt"] = host_round(o.gs_kt + offset, "gs_kt", ctx, 1)
            elif spec.field == "heading" and o.track_deg is not None:
                k += 1
                offset = spec.rate * k
                vals["track_deg"] = (
                    host_round((o.track_deg + offset) % 360.0, "track_deg", ctx, 1) % 360.0
                )
            if not vals:
                continue
            if rssi is not None and o.rssi_dbfs is not None:
                if o.lat is not None:
                    last = obs_state(o)
                    if "lat" in vals:
                        lat_v, lon_v = vals["lat"], vals["lon"]
                        assert isinstance(lat_v, float) and isinstance(lon_v, float)
                        last = State(o.t, lat_v, lon_v, 0.0, 0.0, 0.0, 0.0)
                vals["rssi_dbfs"] = rssi(last or obs_state(o), ctx.rng)
            mods.append(Modification(o.id, vals, offset=offset))
        if not mods:
            raise ValueError(f"{ctx.attack_id}: target has no {spec.field} values to drift")
        return [
            AttackPart(
                icao=target,
                target_icao=target,
                t_onset=ctx.obs[mods[0].src_id].t,
                t_end=ctx.obs[mods[-1].src_id].t,
                magnitude=Magnitude(name="rate", value=spec.rate, unit=spec.unit),
                modified=mods,
                extra={"field": spec.field, "bearing_deg": round(bearing, 3)},
            )
        ]


def _add_velocity(
    gs_kt: float, track_deg: float, add_kt: float, bearing: float
) -> tuple[float, float]:
    ve = gs_kt * math.sin(math.radians(track_deg)) + add_kt * math.sin(math.radians(bearing))
    vn = gs_kt * math.cos(math.radians(track_deg)) + add_kt * math.cos(math.radians(bearing))
    return round(math.hypot(ve, vn), 1), round(math.degrees(math.atan2(ve, vn)) % 360.0, 1) % 360.0
