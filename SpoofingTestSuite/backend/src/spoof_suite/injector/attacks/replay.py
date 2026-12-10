"""Replay: re-sends a recorded track segment later (SCEN-04).

``same_icao`` replays an aircraft's own messages after it has left; ``new_icao`` replays
them under a fresh address. A verbatim same-ICAO replay is invisible to plausibility
checks alone (the path is a real path); the truth record says which variant was used so
the report can say so honestly.

Sources:
    Replay as an ADS-B attack: Strohmeier, Lenders, Martinovic, IEEE COMST 2015 [S2];
    Ying et al., IEEE CNS 2019 [S9]. Limits of plausibility checks against replay:
    .planning/research/FEATURES.md (attack table).
"""

from __future__ import annotations

from adsb_trust.schema.observation import Observation
from spoof_suite.geo import destination
from spoof_suite.injector.attacks.base import (
    Attack,
    AttackContext,
    AttackPart,
    Injected,
    host_round,
    obs_state,
    pick_target,
    register,
    requantize,
    rssi_function,
)
from spoof_suite.injector.specs import ReplaySpec
from spoof_suite.labels.models import Magnitude
from spoof_suite.sim.identity import new_icao


@register
class ReplayAttack(Attack):
    type = "replay"
    CITATIONS = ("S2", "S9")
    ORIGIN = (
        "Messages recorded earlier from a real aircraft are transmitted again later, "
        "unchanged or under another address [S2][S9]."
    )

    def supported(self, ctx: AttackContext) -> str | None:
        spec = ctx.spec
        assert isinstance(spec, ReplaySpec)
        need = spec.min_segment_s + spec.delay_s
        if ctx.t_hi - ctx.t_lo < need:
            return (
                f"recording spans {ctx.t_hi - ctx.t_lo:.1f} s; replay needs at least {need:.0f} s "
                "(segment + delay)"
            )
        return None

    @staticmethod
    def _target(ctx: AttackContext, spec: ReplaySpec) -> str:
        if spec.target.icao is not None or spec.mode == "new_icao":
            latest = ctx.t_hi - spec.delay_s
            return pick_target(ctx, spec.target, after=ctx.t_lo, before=latest)
        # same_icao: the aircraft must leave early enough for its replay to fit afterwards
        fits = []
        for icao in sorted(ctx.by_icao):
            msgs = ctx.by_icao[icao]
            pos = [o for o in msgs if o.lat is not None]
            if len(pos) < spec.target.min_positions:
                continue
            a, last = pos[0].t, max(o.t for o in msgs)
            if min(a + spec.segment_s, last) - a < spec.min_segment_s:
                continue
            if max(spec.delay_s, last - a + 1.0) + a + spec.min_segment_s <= ctx.t_hi:
                fits.append(icao)
        if not fits:
            raise ValueError(f"{ctx.attack_id}: no aircraft leaves early enough to be replayed")
        return fits[int(ctx.rng.integers(len(fits)))]

    def apply(self, ctx: AttackContext) -> list[AttackPart]:
        spec = ctx.spec
        assert isinstance(spec, ReplaySpec)
        rng = ctx.rng
        target = self._target(ctx, spec)
        msgs = ctx.by_icao[target]
        a = max(ctx.t_lo, min(o.t for o in msgs if o.lat is not None))
        b = min(a + spec.segment_s, max(o.t for o in msgs))
        if b - a < spec.min_segment_s:
            raise ValueError(f"{ctx.attack_id}: target {target} has only {b - a:.0f} s to replay")
        shift = spec.delay_s
        if spec.mode == "same_icao":
            shift = max(shift, max(o.t for o in msgs) - a + 1.0)
        if a + shift + spec.min_segment_s > ctx.t_hi:
            raise ValueError(f"{ctx.attack_id}: no room in the recording to replay {target} later")
        icao = target
        if spec.mode == "new_icao":
            icao = new_icao(ctx.profile, rng, ctx.used_icaos)
            ctx.used_icaos.add(icao)
        bearing = spec.bearing_deg if spec.bearing_deg is not None else float(rng.uniform(0, 360))
        rssi = rssi_function(spec.resolved_rf(), ctx)
        out: list[Injected] = []
        for o in msgs:
            if not a <= o.t <= b or o.t + shift > ctx.t_hi:
                continue
            d = o.to_json_dict()
            jitter = 0.0 if spec.verbatim_timing else float(rng.uniform(-0.05, 0.05))
            d.update(icao=icao, t=host_round(o.t + shift + jitter, "t", ctx, 3), id=0)
            if spec.offset_km and o.lat is not None and o.lon is not None:
                lat, lon = destination(o.lat, o.lon, bearing, spec.offset_km * 1000.0)
                d["lat"], d["lon"] = requantize(lat, lon, o, ctx)
            new = Observation.from_json_dict(d)
            if rssi is not None and new.rssi_dbfs is not None:
                d["rssi_dbfs"] = rssi(obs_state(new), rng)
                new = Observation.from_json_dict(d)
            out.append(Injected(new))
        out.sort(key=lambda i: i.obs.t)
        return [
            AttackPart(
                icao=icao,
                target_icao=target if spec.mode == "same_icao" else None,
                t_onset=out[0].obs.t,
                t_end=out[-1].obs.t,
                magnitude=Magnitude(name="delay", value=round(shift, 3), unit="s"),
                injected=out,
                extra={
                    "mode": spec.mode,
                    "src_segment": {"icao": target, "t_start": a, "t_end": b},
                    "verbatim_path": spec.offset_km == 0,
                },
            )
        ]
