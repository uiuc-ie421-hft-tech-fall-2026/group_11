"""Ghost aircraft: adds aircraft that do not exist (SCEN-02).

Sources:
    Practical ghost injection: Costin and Francillon, Black Hat USA 2012 [S3]; lab
    demonstration: Schafer, Lenders, Martinovic, ACNS 2013 [S1]; taxonomy: Strohmeier,
    Lenders, Martinovic, IEEE COMST 2015 [S2]; "ghost injection" label in the Mendeley
    ADS-B Message Injection Attacks Dataset [S4]; Ying et al., IEEE CNS 2019 [S9].
    Spawn rules (edge of coverage or climb-out for T1+) are our design (02-CONTEXT D-41).
"""

from __future__ import annotations

import statistics

from adsb_trust.schema.observation import Observation
from spoof_suite.geo import bearing_deg, destination, haversine_m
from spoof_suite.injector.attacks.base import (
    Attack,
    AttackContext,
    AttackPart,
    Injected,
    make_ident,
    register,
    rssi_function,
)
from spoof_suite.injector.specs import GhostSpec
from spoof_suite.labels.models import Magnitude
from spoof_suite.sim.emitter import emit
from spoof_suite.sim.identity import new_callsign, new_icao
from spoof_suite.sim.trajectory import Leg, Trajectory


def _center_and_radius(ctx: AttackContext) -> tuple[float, float, float]:
    pos = [(o.lat, o.lon) for o in ctx.obs if o.lat is not None and o.lon is not None]
    rec = ctx.receiver
    if rec is not None:
        clat, clon = rec
    else:
        clat = statistics.median(p[0] for p in pos)
        clon = statistics.median(p[1] for p in pos)
    dists = sorted(haversine_m(clat, clon, la, lo) for la, lo in pos)
    radius = dists[int(0.9 * (len(dists) - 1))] if dists else 200_000.0
    return clat, clon, min(radius, 463_000.0)


def _with(o: Observation, **kw: object) -> Observation:
    d = o.to_json_dict()
    d.update(kw)
    return Observation.from_json_dict(d)


@register
class GhostAttack(Attack):
    type = "ghost"
    CITATIONS = ("S1", "S2", "S3", "S4", "S9")
    ORIGIN = (
        "A fake aircraft is created by transmitting position messages for an address that "
        "does not exist [S3][S1]."
    )

    def apply(self, ctx: AttackContext) -> list[AttackPart]:
        spec = ctx.spec
        assert isinstance(spec, GhostSpec)
        rng = ctx.rng
        clat, clon, radius = _center_and_radius(ctx)
        onset, stop = ctx.onset, ctx.t_stop
        parts = []
        for _ in range(spec.count):
            icao = new_icao(ctx.profile, rng, ctx.used_icaos)
            ctx.used_icaos.add(icao)
            k = ctx.profile.sample_kinematic(rng)
            alt, gs = float(k.alt_ft), k.gs_kt
            life = stop - onset + 5.0
            legs = [Leg(life)]
            if spec.tier == "T0":
                lat, lon = destination(
                    clat, clon, float(rng.uniform(0, 360)), radius * float(rng.uniform(0, 1))
                )
                trk = float(rng.uniform(0, 360))
            elif rng.random() < 0.3:
                lat, lon = destination(
                    clat, clon, float(rng.uniform(0, 360)), float(rng.uniform(0, 27_780))
                )
                alt, gs, trk = 1500.0, 170.0, float(rng.uniform(0, 360))
                legs = [
                    Leg(min(life, 300.0), vrate_fpm=2000.0, accel_kt_s=0.4),
                    Leg(max(1.0, life - 300.0)),
                ]
            else:
                lat, lon = destination(clat, clon, float(rng.uniform(0, 360)), radius * 0.95)
                trk = (bearing_deg(lat, lon, clat, clon) + float(rng.uniform(-40, 40))) % 360.0
            traj = Trajectory(
                t0=onset, lat=lat, lon=lon, alt_ft=alt, gs_kt=gs, track_deg=trk, legs=legs
            )
            ident = make_ident(spec.tier, ctx, new_callsign(ctx.profile, rng))
            rssi = rssi_function(spec.resolved_rf(), ctx)
            out = emit(
                traj,
                icao=icao,
                ident=ident,
                host=ctx.host,
                receiver=ctx.receiver,
                rssi_fn=rssi,
                rng=rng,
                t_start=onset,
                t_end=stop,
            )
            if spec.tier == "T0":  # naive: reported velocity does not match the path
                out = [
                    _with(
                        o,
                        gs_kt=float(round(rng.uniform(100, 500))),
                        track_deg=round(float(rng.uniform(0, 359.9)), 1),
                    )
                    if o.gs_kt is not None
                    else o
                    for o in out
                ]
            if not out:
                continue
            parts.append(
                AttackPart(
                    icao=icao,
                    t_onset=min(o.t for o in out),
                    t_end=max(o.t for o in out),
                    magnitude=Magnitude(name="count", value=spec.count, unit="aircraft"),
                    injected=[Injected(o) for o in out],
                    extra={"spawn": "anywhere" if spec.tier == "T0" else "edge_or_climb_out"},
                )
            )
        return parts
