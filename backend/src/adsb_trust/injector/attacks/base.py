"""Attack plug-in contract, registry, and helpers shared by attacks.

Every attack class declares ``CITATIONS`` (keys in sources.toml) and a plain-language
``ORIGIN``; registering a class without them fails at import (cite everything).

Sources:
    02-CONTEXT.md D-37..D-41; attacker tiers: .planning/research/PITFALLS.md Pitfall 1;
    RF models: 02-RESEARCH.md section 3 (Rappaport [S10], Strohmeier et al. [S8],
    Ying et al. [S9]); project rule .planning/CONVENTIONS.md.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar

import numpy as np

from adsb_trust.geo import destination, haversine_m
from adsb_trust.injector.specs import AttackSpec, RfModel, Target
from adsb_trust.labels.models import AttackType, Magnitude, Scalar
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.manifest import RecordingManifest
from adsb_trust.schema.observation import Observation
from adsb_trust.sim.cpr import quantize
from adsb_trust.sim.emitter import Host, Ident, RssiFn
from adsb_trust.sim.profile import AircraftIdentity, FieldProfile
from adsb_trust.sim.rf import PathLoss, fixed
from adsb_trust.sim.trajectory import State
from adsb_trust.sources import check_keys

CATEGORIES = ("A1", "A2", "A3", "A4", "A5", "A7", "B1", "B2")


@dataclass
class AttackContext:
    spec: AttackSpec
    attack_id: str
    obs: list[Observation]
    by_icao: dict[str, list[Observation]]
    manifest: RecordingManifest
    profile: FieldProfile
    host: Host
    rng: np.random.Generator
    used_icaos: set[str]
    t_lo: float
    t_hi: float

    @property
    def receiver(self) -> tuple[float, float] | None:
        r = self.manifest.receiver
        return None if r.lat is None or r.lon is None else (r.lat, r.lon)

    @property
    def onset(self) -> float:
        if self.spec.onset_s is not None:
            return self.t_lo + self.spec.onset_s
        return self.t_lo + self.spec.onset_fraction * (self.t_hi - self.t_lo)

    @property
    def t_stop(self) -> float:
        if self.spec.duration_s is None:
            return self.t_hi
        return min(self.t_hi, self.onset + self.spec.duration_s)

    def has(self, cap: Capability) -> bool:
        return cap in self.manifest.capabilities


@dataclass
class Injected:
    obs: Observation
    offset: float | None = None
    stream: str | None = None


@dataclass
class Modification:
    src_id: int
    values: dict[str, Scalar]
    offset: float | None = None


@dataclass
class AttackPart:
    """One spoofed identity in one attack (a 3-ghost attack has three parts)."""

    icao: str
    t_onset: float
    t_end: float
    magnitude: Magnitude
    target_icao: str | None = None
    injected: list[Injected] = field(default_factory=list)
    modified: list[Modification] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


class Attack:
    type: ClassVar[AttackType]
    CITATIONS: ClassVar[tuple[str, ...]]
    ORIGIN: ClassVar[str]

    def supported(self, ctx: AttackContext) -> str | None:
        """None if the host recording can express this attack, else the reason it can't."""
        return None

    def apply(self, ctx: AttackContext) -> list[AttackPart]:
        raise NotImplementedError


REGISTRY: dict[str, type[Attack]] = {}


def register(cls: type[Attack]) -> type[Attack]:
    cites = getattr(cls, "CITATIONS", ())
    origin = getattr(cls, "ORIGIN", "")
    if not cites or not origin:
        raise TypeError(f"attack {cls.__name__} must declare CITATIONS and ORIGIN")
    check_keys(list(cites))
    REGISTRY[cls.type] = cls
    return cls


def get_attack(type_: str) -> Attack:
    return REGISTRY[type_]()


# ---- helpers ----------------------------------------------------------------------------


def identity_for_tier(tier: str, ctx: AttackContext) -> AircraftIdentity:
    """T2/T3 draw the joint integrity fields from the real profile; T0/T1 make them up."""
    if tier in ("T2", "T3"):
        return ctx.profile.sample_identity(ctx.rng)
    r = ctx.rng
    return AircraftIdentity(
        version=int(r.integers(0, 3)),
        nic=int(r.integers(0, 12)),
        nac_p=int(r.integers(0, 12)),
        nac_v=int(r.integers(0, 5)),
        sil=int(r.integers(0, 4)),
        category=str(r.choice(CATEGORIES)),
    )


def make_ident(tier: str, ctx: AttackContext, callsign: str | None) -> Ident:
    return Ident(callsign=callsign, identity=identity_for_tier(tier, ctx))


def rssi_function(rf: RfModel, ctx: AttackContext) -> RssiFn | None:
    """RSSI for injected messages. attacker_site depends only on the transmitter site."""
    if not ctx.has(Capability.RSSI):
        return None
    rec = ctx.receiver
    if rf.kind == "fixed":
        value = fixed(rf.fixed_dbfs)
        return lambda s, r: value
    if rf.kind == "distance_consistent":
        if rec is None:
            raise ValueError("distance_consistent RSSI needs a known receiver location")
        fit = ctx.profile.rssi_fit
        pl = PathLoss(fit.p0_dbfs, fit.n, fit.sigma_db) if fit else PathLoss()
        return lambda s, r: pl.sample(
            haversine_m(rec[0], rec[1], s.lat, s.lon), r, rf.power_offset_db
        )
    # attacker_site
    if rec is None:
        prof = ctx.profile

        def marginal(s: State, r: np.random.Generator) -> float:
            return fixed(prof.sample_rssi(r) + rf.power_offset_db)

        return marginal
    if rf.site_lat is not None and rf.site_lon is not None:
        site = (rf.site_lat, rf.site_lon)
    else:
        site = destination(
            rec[0], rec[1], float(ctx.rng.uniform(0, 360)), rf.site_distance_km * 1000
        )
    d = haversine_m(rec[0], rec[1], site[0], site[1])
    pl = PathLoss(sigma_db=rf.sigma_db)
    return lambda s, r: pl.sample(d, r, rf.power_offset_db)


def obs_state(o: Observation) -> State:
    """A minimal State for RSSI functions from an observation's claimed position."""
    return State(
        o.t,
        o.lat or 0.0,
        o.lon or 0.0,
        float(o.alt_baro_ft or 0),
        o.gs_kt or 0.0,
        o.track_deg or 0.0,
        0.0,
    )


def pick_target(
    ctx: AttackContext, target: Target, *, after: float, before: float | None = None
) -> str:
    if target.icao is not None:
        if target.icao not in ctx.by_icao:
            raise ValueError(f"target {target.icao} is not in the recording")
        return target.icao
    eligible = []
    for icao in sorted(ctx.by_icao):
        if icao.startswith("~"):
            continue
        pos = [o for o in ctx.by_icao[icao] if o.lat is not None]
        later = [o for o in pos if o.t >= after and (before is None or o.t <= before)]
        if len(pos) < target.min_positions or not later:
            continue
        if target.min_alt_ft is not None and not any(
            (o.alt_baro_ft or 0) >= target.min_alt_ft for o in pos
        ):
            continue
        eligible.append(icao)
    if not eligible:
        raise ValueError(f"no eligible target aircraft for {ctx.attack_id} ({target})")
    return eligible[int(ctx.rng.integers(len(eligible)))]


def requantize(lat: float, lon: float, o: Observation, ctx: AttackContext) -> tuple[float, float]:
    """Put a moved position back on the CPR grid with the host's decimal places."""
    fmt = o.cpr_fmt if o.cpr_fmt is not None else int(ctx.rng.integers(2))
    qlat, qlon = quantize(lat, lon, fmt)
    nd_lat = ctx.profile.decimals.get("lat", 6) if ctx.profile.src == ctx.host.src else 6
    nd_lon = ctx.profile.decimals.get("lon", 6) if ctx.profile.src == ctx.host.src else 6
    return round(qlat, nd_lat), round(qlon, nd_lon)


def rssi_change(
    o: Observation,
    rssi: Callable[[State, np.random.Generator], float] | None,
    ctx: AttackContext,
    claimed: State,
) -> dict[str, Scalar]:
    if rssi is None or o.rssi_dbfs is None:
        return {}
    return {"rssi_dbfs": rssi(claimed, ctx.rng)}
