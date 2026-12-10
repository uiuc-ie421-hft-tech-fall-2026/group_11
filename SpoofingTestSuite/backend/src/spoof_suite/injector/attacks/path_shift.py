"""Altered path (trajectory modification): moves a real aircraft's reported positions by
a fixed offset from the attack onset (SCEN-03). Earlier messages are untouched.

Sources:
    Trajectory modification of a real aircraft: Schafer, Lenders, Martinovic, ACNS 2013
    [S1]; Strohmeier, Lenders, Martinovic, IEEE COMST 2015 [S2]; "path modification"
    label in the Mendeley ADS-B Message Injection Attacks Dataset [S4].
    Only post-onset messages are positive: .planning/research/PITFALLS.md Pitfall 2.
"""

from __future__ import annotations

import math

from spoof_suite.geo import destination, enu_offset, enu_to_latlon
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
from spoof_suite.injector.specs import PathShiftSpec
from spoof_suite.labels.models import Magnitude, Scalar
from spoof_suite.sim.trajectory import State


@register
class PathShiftAttack(Attack):
    type = "path_shift"
    CITATIONS = ("S1", "S2", "S4")
    ORIGIN = (
        "A real aircraft's reported positions are moved, by modifying or overpowering its "
        "messages, so it appears somewhere it is not [S1][S2]."
    )

    def apply(self, ctx: AttackContext) -> list[AttackPart]:
        spec = ctx.spec
        assert isinstance(spec, PathShiftSpec)
        target = pick_target(ctx, spec.target, after=ctx.onset, before=ctx.t_stop)
        msgs = [o for o in ctx.by_icao[target] if ctx.onset <= o.t <= ctx.t_stop]
        bearing = (
            spec.bearing_deg if spec.bearing_deg is not None else float(ctx.rng.uniform(0, 360))
        )
        offset_m = spec.offset_km * 1000.0
        rssi = rssi_function(spec.resolved_rf(), ctx)
        p0 = next(o for o in msgs if o.lat is not None)
        ang = math.radians(spec.rotate_deg)
        mods: list[Modification] = []
        claimed = obs_state(p0)
        for o in msgs:
            vals: dict[str, Scalar] = {}
            if o.lat is not None and o.lon is not None:
                lat, lon = o.lat, o.lon
                if spec.rotate_deg:
                    e, n = enu_offset(p0.lat, p0.lon, lat, lon)  # type: ignore[arg-type]
                    e, n = (
                        e * math.cos(ang) + n * math.sin(ang),
                        -e * math.sin(ang) + n * math.cos(ang),
                    )
                    lat, lon = enu_to_latlon(p0.lat, p0.lon, e, n)  # type: ignore[arg-type]
                lat, lon = destination(lat, lon, bearing, offset_m)
                lat, lon = requantize(lat, lon, o, ctx)
                vals.update(lat=lat, lon=lon)
                claimed = State(o.t, lat, lon, 0.0, 0.0, 0.0, 0.0)
            if spec.rotate_deg and spec.tier != "T0" and o.track_deg is not None:
                vals["track_deg"] = (
                    host_round((o.track_deg + spec.rotate_deg) % 360.0, "track_deg", ctx, 1) % 360.0
                )
            if rssi is not None and o.rssi_dbfs is not None:
                vals["rssi_dbfs"] = rssi(claimed, ctx.rng)
            if vals:
                mods.append(Modification(o.id, vals, offset=spec.offset_km))
        return [
            AttackPart(
                icao=target,
                target_icao=target,
                t_onset=min(ctx.obs[m.src_id].t for m in mods),
                t_end=max(ctx.obs[m.src_id].t for m in mods),
                magnitude=Magnitude(name="offset", value=spec.offset_km, unit="km"),
                modified=mods,
                extra={"bearing_deg": round(bearing, 3)},
            )
        ]
