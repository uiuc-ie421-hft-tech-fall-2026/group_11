"""Field profile: statistics measured from a real recording, used to make fakes look real.

Injected and simulated aircraft draw their integrity fields, category, callsign shape,
ICAO prefix, altitude/speed and signal strength from here instead of inventing values,
so they cannot be told apart by those fields (SCEN-08, research PITFALLS Pitfall 2).
Counts are kept as plain tables (no fitted distributions) so small data stays honest.

Credit:
    The committed profile is measured from test.txt of Group 10's "Hesperus" project
    (UIUC; Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT
    license). See CREDITS.md.

Sources:
    Field meanings: dump1090-fa README-json.md (https://github.com/flightaware/dump1090)
    and J. Sun, The 1090 Megahertz Riddle [S7]. Data: Hesperus test.txt [S18].
    Method (sample real joint statistics): 02-CONTEXT.md D-33; PITFALLS Pitfall 2.
"""

from __future__ import annotations

import json
import math
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import obs_path, read_manifest
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.manifest import ReceiverInfo
from adsb_trust.schema.observation import Observation

GROUP10_CREDIT = (
    "Sample ADS-B data (test.txt) and the Cesium globe come from Hesperus, UIUC Group 10 "
    "(Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan), MIT License, "
    "copyright 2025 Derek Warner; see group_10_project-main/README.md and LICENSE."
)
REQUIRED = {"v", "id", "t", "src", "icao", "kind"}
INTEGRITY_FIELDS = ("version", "nic", "nac_p", "nac_v", "sil", "category")
DECIMAL_FIELDS = ("t", "lat", "lon", "gs_kt", "track_deg", "rssi_dbfs")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Counted(_Model):
    value: str
    count: int = Field(ge=1)


class AircraftIdentity(_Model):
    """Per-aircraft joint values; null means the aircraft never sent that field."""

    version: int | None = None
    nic: int | None = None
    nac_p: int | None = None
    nac_v: int | None = None
    sil: int | None = None
    category: str | None = None


class JointCount(_Model):
    identity: AircraftIdentity
    count: int = Field(ge=1)


class Kinematic(_Model):
    category: str | None
    alt_ft: int
    gs_kt: float


class RssiFit(_Model):
    """rssi_dbfs = p0_dbfs - 10 * n * log10(range_km) + noise(sigma_db)."""

    p0_dbfs: float
    n: float
    sigma_db: float


class FieldProfile(_Model):
    schema_version: Literal["1.0"] = "1.0"
    source_name: str
    source_sha256: str
    credit: str | None
    src: str
    observations: int
    aircraft: int
    receiver: ReceiverInfo
    capabilities: list[Capability]
    snapshot_times: list[float] | None = Field(
        description="Snapshot times of an aircraft.json source (null for per-message sources)"
    )
    joint: list[JointCount]
    presence: dict[str, list[Counted]]
    callsign_shapes: list[Counted]
    callsign_prefixes: list[Counted]
    icao_prefixes: list[Counted]
    rssi: list[Counted]
    decimals: dict[str, int]
    kinematics: list[Kinematic]
    rates_hz: dict[str, float] | None
    snapshot_fresh: dict[str, float] | None = Field(
        default=None,
        description="aircraft.json sources: share of snapshots in which an aircraft has a new "
        "line of each kind (stale repeats are dropped by the converter)",
    )
    rssi_fit: RssiFit | None

    # ---- sampling helpers (all take an explicit Generator) ----

    def sample_identity(self, rng: np.random.Generator) -> AircraftIdentity:
        return self.joint[_pick(rng, [j.count for j in self.joint])].identity

    def sample_presence(self, kind: str, rng: np.random.Generator) -> frozenset[str] | None:
        options = self.presence.get(kind)
        if not options:
            return None
        chosen = options[_pick(rng, [o.count for o in options])].value
        return frozenset(chosen.split(",")) if chosen else frozenset()

    def sample_counted(self, table: Sequence[Counted], rng: np.random.Generator) -> str:
        return table[_pick(rng, [c.count for c in table])].value

    def sample_kinematic(self, rng: np.random.Generator) -> Kinematic:
        return self.kinematics[int(rng.integers(len(self.kinematics)))]

    def sample_rssi(self, rng: np.random.Generator) -> float:
        return float(self.sample_counted(self.rssi, rng))


def _pick(rng: np.random.Generator, weights: Sequence[int]) -> int:
    w = np.asarray(weights, dtype=float)
    return int(rng.choice(len(w), p=w / w.sum()))


def callsign_shape(cs: str) -> str:
    return re.sub(r"[0-9]", "9", re.sub(r"[A-Z]", "A", cs))


def _decimals(x: float) -> int:
    s = repr(float(x))
    return 0 if "e" in s or "." not in s else len(s.split(".")[1].rstrip("0"))


def _counted(c: Counter[str]) -> list[Counted]:
    return [Counted(value=k, count=v) for k, v in sorted(c.items())]


def snapshot_times_from_method(method: str, t_max: float | None) -> list[float] | None:
    """Rebuild aircraft.json snapshot times from the Phase 1 converter's time method."""
    m = re.search(r"gaps_s=([0-9.,]+)", method)
    if m:
        out = [0.0]
        for g in m.group(1).split(","):
            out.append(round(out[-1] + float(g), 6))
        return out
    if t_max is None:
        return None
    return [float(i) for i in range(int(math.floor(t_max)) + 1)]


def _rssi_fit(obs: Sequence[Observation], receiver: ReceiverInfo) -> RssiFit | None:
    if receiver.lat is None or receiver.lon is None:
        return None
    from spoof_suite.geo import haversine_m

    xs, ys = [], []
    for o in obs:
        if o.lat is not None and o.lon is not None and o.rssi_dbfs is not None:
            d = haversine_m(receiver.lat, receiver.lon, o.lat, o.lon) / 1000.0
            if d > 1.0:
                xs.append(math.log10(d))
                ys.append(o.rssi_dbfs)
    if len(xs) < 20:
        return None
    slope, intercept = np.polyfit(np.asarray(xs), np.asarray(ys), 1)
    resid = np.asarray(ys) - (intercept + slope * np.asarray(xs))
    return RssiFit(
        p0_dbfs=round(float(intercept), 3),
        n=round(float(-slope / 10.0), 4),
        sigma_db=round(float(resid.std()), 3),
    )


def measure(rec_dir: Path, *, credit: str | None = None) -> FieldProfile:
    manifest = read_manifest(rec_dir)
    obs = list(read_observations(obs_path(rec_dir)))
    if not obs:
        raise ValueError(f"{rec_dir}: empty recording, nothing to profile")
    if credit is None and manifest.source.format == "hesperus-json":
        credit = GROUP10_CREDIT

    last: dict[str, dict[str, object]] = defaultdict(dict)
    presence: dict[str, Counter[str]] = defaultdict(Counter)
    decimals: dict[str, int] = {}
    shapes: Counter[str] = Counter()
    prefixes: Counter[str] = Counter()
    rssi: Counter[str] = Counter()
    seen_cs: dict[str, str] = {}
    times: dict[str, list[float]] = defaultdict(list)
    kind_counts: dict[tuple[str, str], int] = Counter()
    for o in obs:
        d = o.to_json_dict()
        presence[o.kind][",".join(sorted(set(d) - REQUIRED))] += 1
        for f in INTEGRITY_FIELDS + ("alt_baro_ft", "gs_kt", "on_ground"):
            if d.get(f) is not None:
                last[o.icao][f] = d[f]
        for f in DECIMAL_FIELDS:
            if d.get(f) is not None:
                decimals[f] = max(decimals.get(f, 0), _decimals(d[f]))
        if o.callsign:
            seen_cs[o.icao] = o.callsign
        if o.rssi_dbfs is not None:
            rssi[f"{o.rssi_dbfs:.1f}"] += 1
        times[o.icao].append(o.t)
        kind_counts[(o.icao, o.kind)] += 1

    joint: Counter[str] = Counter()
    kin: list[Kinematic] = []
    for icao in sorted(last):
        vals = last[icao]
        ident = AircraftIdentity(**{f: vals.get(f) for f in INTEGRITY_FIELDS})  # type: ignore[arg-type]
        joint[ident.model_dump_json()] += 1
        alt, gs = vals.get("alt_baro_ft"), vals.get("gs_kt")
        if isinstance(alt, int) and isinstance(gs, int | float) and not vals.get("on_ground"):
            kin.append(Kinematic(category=ident.category, alt_ft=alt, gs_kt=float(gs)))
    for cs in seen_cs.values():
        shape = callsign_shape(cs)
        shapes[shape] += 1
        if shape.startswith("AAA"):
            prefixes[cs[:3]] += 1
    icao_prefix: Counter[str] = Counter(i[:2] for i in times if not i.startswith("~"))

    rates: dict[str, float] | None = None
    if Capability.TIMESTAMPS in manifest.capabilities:
        rates = {}
        for kind in sorted({k for _, k in kind_counts}):
            per = []
            for icao, ts in times.items():
                span = max(ts) - min(ts)
                n = kind_counts.get((icao, kind), 0)
                if span > 10 and n:
                    per.append(n / span)
            if per:
                rates[kind] = round(statistics.median(per), 4)

    snapshot_times = None
    fresh: dict[str, float] | None = None
    if manifest.source.format == "hesperus-json":
        snapshot_times = snapshot_times_from_method(manifest.time.method, manifest.t_max)
        if snapshot_times:
            fresh = {}
            n_snap = len(snapshot_times)
            for kind in ("position", "snapshot"):
                icaos = {i for (i, k) in kind_counts if k == kind}
                lines = sum(v for (i, k), v in kind_counts.items() if k == kind)
                if icaos:
                    fresh[kind] = round(min(1.0, lines / (len(icaos) * n_snap)), 4)

    return FieldProfile(
        source_name=manifest.name,
        source_sha256=manifest.output.sha256,
        credit=credit,
        src=obs[0].src,
        observations=len(obs),
        aircraft=len(times),
        receiver=manifest.receiver,
        capabilities=manifest.capabilities,
        snapshot_times=snapshot_times,
        joint=[
            JointCount(identity=AircraftIdentity.model_validate_json(k), count=v)
            for k, v in sorted(joint.items())
        ],
        presence={k: _counted(v) for k, v in sorted(presence.items())},
        callsign_shapes=_counted(shapes),
        callsign_prefixes=_counted(prefixes),
        icao_prefixes=_counted(icao_prefix),
        rssi=_counted(rssi),
        decimals=dict(sorted(decimals.items())),
        kinematics=kin,
        rates_hz=rates,
        snapshot_fresh=fresh,
        rssi_fit=_rssi_fit(obs, manifest.receiver),
    )


def profile_json(p: FieldProfile) -> str:
    return json.dumps(p.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def load_profile(path: Path) -> FieldProfile:
    return FieldProfile.model_validate_json(path.read_text("utf-8"))
