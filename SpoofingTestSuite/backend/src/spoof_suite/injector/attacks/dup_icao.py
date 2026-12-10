"""Duplicate ICAO (masquerade): a second aircraft uses a real aircraft's address while the
real one is still flying, so two tracks share one identity (SCEN-05).

Only the clone's messages are labeled (``stream: spoof``); the real aircraft's messages
stay legit. Needs a per-message source: aircraft.json merges messages by ICAO, so a
duplicate address cannot appear in it.

Sources:
    Impersonation / address spoofing: Strohmeier, Lenders, Martinovic, IEEE COMST 2015
    [S2]; Ying et al., IEEE CNS 2019 [S9]. Rarity of real duplicates and the need for
    injected ones: .planning/research/PITFALLS.md Pitfall 14.
"""

from __future__ import annotations

from adsb_trust.schema.capability import Capability
from spoof_suite.geo import destination
from spoof_suite.injector.attacks.base import (
    Attack,
    AttackContext,
    AttackPart,
    Injected,
    make_ident,
    pick_target,
    register,
    rssi_function,
)
from spoof_suite.injector.specs import DupIcaoSpec
from spoof_suite.labels.models import Magnitude
from spoof_suite.sim.emitter import Ident, emit
from spoof_suite.sim.profile import AircraftIdentity
from spoof_suite.sim.trajectory import Leg, Trajectory


@register
class DupIcaoAttack(Attack):
    type = "dup_icao"
    CITATIONS = ("S2", "S9")
    ORIGIN = (
        "A second transmitter uses a real aircraft's 24-bit address while that aircraft is "
        "still flying, so one identity appears in two places [S2]."
    )

    def supported(self, ctx: AttackContext) -> str | None:
        if not ctx.has(Capability.PER_MESSAGE):
            return (
                "recording lacks per_message: aircraft.json merges messages by ICAO, so a "
                "duplicate address cannot appear in this recording"
            )
        return None

    def apply(self, ctx: AttackContext) -> list[AttackPart]:
        spec = ctx.spec
        assert isinstance(spec, DupIcaoSpec)
        rng = ctx.rng
        onset, stop = ctx.onset, ctx.t_stop
        target = pick_target(ctx, spec.target, after=stop - 1.0)
        msgs = ctx.by_icao[target]
        before = [o for o in msgs if o.t <= onset] or msgs
        pos = [o for o in before if o.lat is not None][-1]
        vel = [o for o in before if o.gs_kt is not None]
        gs = vel[-1].gs_kt if vel and vel[-1].gs_kt else 400.0
        trk = (
            vel[-1].track_deg
            if vel and vel[-1].track_deg is not None
            else float(rng.uniform(0, 360))
        )
        alt = float(next((o.alt_baro_ft for o in reversed(before) if o.alt_baro_ft), 30000))
        assert pos.lat is not None and pos.lon is not None
        lat, lon = destination(
            pos.lat, pos.lon, float(rng.uniform(0, 360)), spec.separation_km * 1000.0
        )
        traj = Trajectory(
            t0=onset,
            lat=lat,
            lon=lon,
            alt_ft=alt,
            gs_kt=gs,
            track_deg=trk,
            legs=[Leg(stop - onset + 5.0)],
        )
        callsign = next((o.callsign for o in msgs if o.callsign), None)
        if spec.tier in ("T2", "T3"):
            ident = Ident(callsign, _copy_identity(msgs))
        else:
            ident = make_ident(spec.tier, ctx, callsign)
        out = emit(
            traj,
            icao=target,
            ident=ident,
            host=ctx.host,
            receiver=ctx.receiver,
            rssi_fn=rssi_function(spec.resolved_rf(), ctx),
            rng=rng,
            t_start=onset,
            t_end=stop,
        )
        return [
            AttackPart(
                icao=target,
                target_icao=target,
                t_onset=out[0].t,
                t_end=out[-1].t,
                magnitude=Magnitude(name="separation", value=spec.separation_km, unit="km"),
                injected=[Injected(o, stream="spoof") for o in out],
            )
        ]


def _copy_identity(msgs: list) -> AircraftIdentity:  # type: ignore[type-arg]
    vals: dict[str, object] = {}
    for o in msgs:
        for f in ("version", "nic", "nac_p", "nac_v", "sil", "category"):
            v = getattr(o, f)
            if v is not None:
                vals[f] = v
    return AircraftIdentity.model_validate(vals)
