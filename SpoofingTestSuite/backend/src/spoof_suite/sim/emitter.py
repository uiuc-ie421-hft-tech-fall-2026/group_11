"""Emitter: turns a trajectory into observations the way a receiver would have logged them.

Per-message hosts (sim, beast, sbs) get position/velocity/ident/status messages at ADS-B
broadcast intervals with random jitter and range-dependent loss. aircraft.json hosts get
``position`` + ``snapshot`` lines on the host's snapshot times, shaped like the Phase 1
Hesperus converter's output. Values are quantized like the real system (CPR grid,
25 ft altitude, 64 ft/min vertical rate) and only fields the host can carry are kept.
When the profile comes from the same kind of host, the set of fields present on each
line is drawn from the real presence patterns, so "always complete" records cannot leak.

Sources:
    Broadcast intervals (position and velocity about every 0.5 s, identification about
    every 5 s, operational status about every 2.5 s) and field resolutions: RTCA
    DO-260B [S6] as summarised in J. Sun, The 1090 Megahertz Riddle [S7].
    aircraft.json snapshot behaviour (seen / seen_pos ages): dump1090-fa README-json.md
    and the Phase 1 converter (ingest/hesperus_json.py, Group 10 data [S18]).
    The reception-probability curve (logistic in range, 50% at 350 km) is our assumption.
    Leak avoidance: .planning/research/PITFALLS.md Pitfall 2.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import OBS_SCHEMA_VERSION, Observation
from spoof_suite.geo import haversine_m
from spoof_suite.sim.cpr import quantize
from spoof_suite.sim.profile import AircraftIdentity, FieldProfile
from spoof_suite.sim.trajectory import State, Trajectory

# (kind, min interval s, max interval s)
SCHEDULE = (
    ("position", 0.4, 0.6),
    ("velocity", 0.4, 0.6),
    ("ident", 4.8, 5.2),
    ("status", 2.4, 2.6),
)
INTEGRITY = ("nic", "nac_p", "nac_v", "sil", "version")
VELOCITY = ("gs_kt", "track_deg", "vrate_fpm")
JOINT_IDENTITY = tuple(AircraftIdentity.model_fields)
IDENTITY = ("callsign", "category")

RssiFn = Callable[[State, np.random.Generator], float]


@dataclass(frozen=True, slots=True)
class Host:
    """What the recording we emit into looks like."""

    src: str
    capabilities: frozenset[Capability]
    snapshot_times: tuple[float, ...] | None = None
    profile: FieldProfile | None = None

    @property
    def snapshot(self) -> bool:
        return self.snapshot_times is not None


@dataclass(frozen=True, slots=True)
class Ident:
    callsign: str | None
    identity: AircraftIdentity


@dataclass(slots=True)
class EmitOptions:
    dropouts: list[tuple[float, float]] = field(default_factory=list)
    integrity_dips: list[tuple[float, float, int, int]] = field(default_factory=list)
    reception_scale: float = 1.0
    r50_km: float = 350.0
    width_km: float = 40.0
    base_prob: float = 0.92
    dropped: int = 0
    dropout_removed: int = 0


def reception_prob(range_m: float | None, opt: EmitOptions) -> float:
    if range_m is None:
        return opt.base_prob * opt.reception_scale
    x = (range_m / 1000.0 - opt.r50_km) / opt.width_km
    return opt.base_prob * opt.reception_scale / (1.0 + math.exp(min(50.0, x)))


def _round_to(x: float, step: float) -> int:
    return int(round(x / step) * step)


def _decimals(host: Host, name: str, default: int) -> int:
    if host.profile is not None and host.profile.src == host.src:
        return host.profile.decimals.get(name, default)
    return default


def _fields(
    kind: str, s: State, ident: Ident, host: Host, fmt: int, t: float, opt: EmitOptions
) -> dict[str, object]:
    idn = ident.identity
    nic, nac_p = idn.nic, idn.nac_p
    for a, b, dn, dp in opt.integrity_dips:
        if a <= t <= b:
            nic, nac_p = dn, dp
    d: dict[str, object] = {}
    if kind in ("position", "snapshot_pos"):
        lat, lon = quantize(s.lat, s.lon, fmt)
        d["lat"] = round(lat, _decimals(host, "lat", 6))
        d["lon"] = round(lon, _decimals(host, "lon", 6))
        d["alt_baro_ft"] = _round_to(s.alt_ft, 25)
        d.update(nic=nic)
        if kind == "snapshot_pos":
            d.update(nac_p=nac_p, sil=idn.sil, version=idn.version)
    if kind in ("velocity", "snapshot"):
        d["gs_kt"] = round(s.gs_kt, _decimals(host, "gs_kt", 0))
        d["track_deg"] = round(s.track_deg, _decimals(host, "track_deg", 1)) % 360.0
        d["vrate_fpm"] = _round_to(s.vrate_fpm, 64)
        d["nac_v"] = idn.nac_v
    if kind in ("ident", "snapshot"):
        d["callsign"] = ident.callsign
        d["category"] = idn.category
    if kind in ("status", "snapshot"):
        d.update(nac_p=nac_p, sil=idn.sil, version=idn.version)
    if kind == "snapshot":
        d["alt_baro_ft"] = _round_to(s.alt_ft, 25)
    return d


def _filter(
    d: dict[str, object],
    kind: str,
    host: Host,
    rng: np.random.Generator,
    patterns: dict[str, frozenset[str] | None],
) -> dict[str, object]:
    """Drop fields the host cannot carry, then apply this aircraft's presence pattern.

    The pattern is drawn once per aircraft and message kind (``patterns`` caches it): in
    real feeds an aircraft that does not send a field keeps not sending it, so drawing it
    per message would make injected aircraft flicker in a way real ones do not."""
    caps = host.capabilities
    out = {}
    for k, v in d.items():
        if v is None:
            continue
        if k in INTEGRITY and Capability.INTEGRITY not in caps:
            continue
        if k in VELOCITY and Capability.VELOCITY not in caps:
            continue
        if k in IDENTITY and Capability.IDENTITY not in caps:
            continue
        out[k] = v
    if host.profile is not None and host.profile.src == host.src:
        if kind not in patterns:
            drawn = host.profile.sample_presence(kind, rng)
            patterns[kind] = None if drawn is None else frozenset(drawn)
        allowed = patterns[kind]
        if allowed is not None:
            # Identity fields already come from the profile's joint identity table; letting
            # the pattern drop them too would sample their absence twice.
            keep = set(JOINT_IDENTITY) | ({"lat", "lon"} if kind == "position" else set())
            out = {k: v for k, v in out.items() if k in allowed or k in keep}
    return out


def _obs(t: float, icao: str, kind: str, host: Host, d: dict[str, object]) -> Observation:
    data: dict[str, object] = dict(d)
    nd = _decimals(host, "t", 3)
    data.update(v=OBS_SCHEMA_VERSION, id=0, t=round(t, nd), src=host.src, icao=icao, kind=kind)
    return Observation.from_json_dict(data)


def emit(
    traj: Trajectory,
    *,
    icao: str,
    ident: Ident,
    host: Host,
    receiver: tuple[float, float] | None,
    rssi_fn: RssiFn | None,
    rng: np.random.Generator,
    t_start: float,
    t_end: float,
    options: EmitOptions | None = None,
) -> list[Observation]:
    """Observations for one aircraft between t_start and t_end (ids are 0; the caller
    assigns them). Never reads a clock: all randomness comes from ``rng``."""
    opt = options or EmitOptions()
    t_end = min(t_end, traj.t_end)
    has_rssi = Capability.RSSI in host.capabilities and rssi_fn is not None

    def rng_range(s: State) -> float | None:
        return None if receiver is None else haversine_m(receiver[0], receiver[1], s.lat, s.lon)

    def dropped(t: float) -> bool:
        return any(a <= t <= b for a, b in opt.dropouts)

    out: list[Observation] = []
    patterns: dict[str, frozenset[str] | None] = {}
    if host.snapshot:
        assert host.snapshot_times is not None
        fresh = (host.profile.snapshot_fresh if host.profile else None) or {}
        for snap_t in host.snapshot_times:
            if not t_start <= snap_t <= t_end:
                continue
            s = traj.state_at(snap_t)
            if dropped(snap_t):
                opt.dropout_removed += 1
                continue
            if rng.random() > reception_prob(rng_range(s), opt):
                opt.dropped += 1
                continue
            rssi = rssi_fn(s, rng) if has_rssi and rssi_fn else None
            if rng.random() < fresh.get("position", 1.0):
                tp = snap_t - float(rng.uniform(0.0, 0.6))
                sp = traj.state_at(tp)
                d = _fields("snapshot_pos", sp, ident, host, int(rng.integers(2)), tp, opt)
                if rssi is not None:
                    d["rssi_dbfs"] = rssi
                out.append(
                    _obs(tp, icao, "position", host, _filter(d, "position", host, rng, patterns))
                )
            if rng.random() < fresh.get("snapshot", 1.0):
                ts = snap_t - float(rng.uniform(0.0, 0.4))
                d = _fields("snapshot", traj.state_at(ts), ident, host, 0, ts, opt)
                if rssi is not None:
                    d["rssi_dbfs"] = rssi
                out.append(
                    _obs(ts, icao, "snapshot", host, _filter(d, "snapshot", host, rng, patterns))
                )
        out.sort(key=lambda o: o.t)
        return out

    for kind, lo, hi in SCHEDULE:
        t = t_start + float(rng.uniform(0.0, hi))
        fmt = int(rng.integers(2))
        while t <= t_end:
            s = traj.state_at(t)
            if dropped(t):
                opt.dropout_removed += 1
            elif rng.random() > reception_prob(rng_range(s), opt):
                opt.dropped += 1
            else:
                d = _fields(kind, s, ident, host, fmt, t, opt)
                if has_rssi and rssi_fn is not None:
                    d["rssi_dbfs"] = rssi_fn(s, rng)
                out.append(_obs(t, icao, kind, host, _filter(d, kind, host, rng, patterns)))
            if kind == "position":
                fmt ^= 1
            t += float(rng.uniform(lo, hi))
    out.sort(key=lambda o: o.t)
    return out


def host_from(
    src: str,
    capabilities: Sequence[Capability],
    profile: FieldProfile | None,
    snapshot_times: Sequence[float] | None,
) -> Host:
    return Host(
        src=src,
        capabilities=frozenset(capabilities),
        snapshot_times=tuple(snapshot_times) if snapshot_times is not None else None,
        profile=profile,
    )
