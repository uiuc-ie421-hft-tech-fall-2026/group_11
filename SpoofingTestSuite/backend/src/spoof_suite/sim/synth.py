"""``adsbt synth``: seeded benign traffic around a receiver, written as a normal recording.

Our only real recording (Group 10's test.txt) covers about 9 s, which is too short for
replay, drift or time-to-detect. This simulator makes minutes of plausible traffic
(overflights, arrivals, departures) with field values drawn from the test.txt profile,
plus optional benign "hard negative" events. Output is flagged ``synthetic: true`` and
``time.kind: synthetic`` everywhere, so no result on it is mistaken for real-world
performance.

Credit:
    Field statistics come from Group 10's Hesperus test.txt (UIUC; Derek Warner, Vani
    Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT license). See CREDITS.md.

Sources:
    Pattern "synthesise baseline traffic, mark it synthetic": .planning/research/STACK.md
    (Stack Patterns). Airport reference points (KORD, KMDW, KRFD, KCMI): FAA NASR [S21].
    Traffic mix, spawn process and climb/descent profiles are our assumptions
    (docs/simulator.md). Data: Hesperus test.txt [S18].
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from dataclasses import dataclass, field
from importlib.metadata import version as pkg_version
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from adsb_trust.recording.writer import write_recording
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.manifest import ReceiverInfo, RecordingManifest, SourceInfo, TimeInfo
from adsb_trust.schema.observation import Observation
from spoof_suite.geo import KT_MS, bearing_deg, destination, haversine_m
from spoof_suite.labels.models import BenignEvent
from spoof_suite.rng import stable_hash, stream
from spoof_suite.sim import benign
from spoof_suite.sim.emitter import EmitOptions, Host, Ident, emit
from spoof_suite.sim.identity import new_callsign, new_icao
from spoof_suite.sim.profile import FieldProfile, Kinematic, load_profile
from spoof_suite.sim.rf import PathLoss
from spoof_suite.sim.trajectory import Leg, Trajectory

SYNTH_CAPABILITIES = frozenset(
    {
        Capability.POSITION,
        Capability.VELOCITY,
        Capability.IDENTITY,
        Capability.RSSI,
        Capability.RSSI_PER_MESSAGE,
        Capability.INTEGRITY,
        Capability.PER_MESSAGE,
        Capability.TIMESTAMPS,
    }
)
EVENTS_FILE = "benign_events.json"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Airport(_Model):
    code: str
    lat: float
    lon: float


class Events(_Model):
    types: list[str] = Field(default_factory=list)
    per_type: int = Field(default=1, ge=0)


class SynthConfig(_Model):
    name: str
    duration_s: float = Field(gt=0)
    coverage_km: float = Field(default=463.0, gt=0)
    mean_aircraft: float = Field(default=80.0, gt=0)
    profile: str
    receiver: ReceiverInfo
    airports: list[Airport] = Field(default_factory=list)
    events: Events = Events()
    mix: dict[str, float] = Field(
        default_factory=lambda: {"overflight": 0.5, "arrival": 0.25, "departure": 0.25}
    )


@dataclass
class Flight:
    icao: str
    ident: Ident
    kind: str
    t0: float
    lat: float
    lon: float
    alt_ft: float
    gs_kt: float
    track_deg: float
    legs: list[Leg]
    options: EmitOptions = field(default_factory=EmitOptions)

    @property
    def t_end(self) -> float:
        return self.t0 + sum(leg.duration_s for leg in self.legs)

    def trajectory(self) -> Trajectory:
        return Trajectory(
            t0=self.t0,
            lat=self.lat,
            lon=self.lon,
            alt_ft=self.alt_ft,
            gs_kt=self.gs_kt,
            track_deg=self.track_deg,
            legs=self.legs,
        )


def load_config(path: Path) -> SynthConfig:
    return SynthConfig.model_validate(tomllib.loads(path.read_text("utf-8")))


def _cruise(profile: FieldProfile, rng: np.random.Generator) -> Kinematic:
    high = [k for k in profile.kinematics if k.alt_ft >= 15000 and k.gs_kt >= 250]
    pool = high or list(profile.kinematics)
    return pool[int(rng.integers(len(pool)))]


def _receiver(cfg: SynthConfig) -> tuple[float, float]:
    if cfg.receiver.lat is None or cfg.receiver.lon is None:
        raise ValueError("synth needs a receiver location")
    return cfg.receiver.lat, cfg.receiver.lon


def make_flight(
    kind: str,
    t0: float,
    cfg: SynthConfig,
    profile: FieldProfile,
    rng: np.random.Generator,
    used: set[str],
) -> Flight:
    rlat, rlon = _receiver(cfg)
    icao = new_icao(profile, rng, used)
    used.add(icao)
    ident = Ident(callsign=new_callsign(profile, rng), identity=profile.sample_identity(rng))
    edge_brg = float(rng.uniform(0, 360))
    elat, elon = destination(rlat, rlon, edge_brg, cfg.coverage_km * 1000.0)
    if kind == "departure" and cfg.airports:
        ap = cfg.airports[int(rng.integers(len(cfg.airports)))]
        gs = 160.0
        legs = [Leg(600.0, vrate_fpm=2500.0, accel_kt_s=0.4), Leg(4000.0)]
        return Flight(
            icao, ident, kind, t0, ap.lat, ap.lon, 1000.0, gs, float(rng.uniform(0, 360)), legs
        )
    k = _cruise(profile, rng)
    if kind == "arrival" and cfg.airports:
        ap = cfg.airports[int(rng.integers(len(cfg.airports)))]
        trk = bearing_deg(elat, elon, ap.lat, ap.lon)
        d = haversine_m(elat, elon, ap.lat, ap.lon)
        v = k.gs_kt * KT_MS
        cruise_s = max(0.0, (d - 150_000.0) / v)
        desc_s = min(d, 150_000.0) / ((k.gs_kt + 170.0) / 2 * KT_MS)
        legs = [
            Leg(cruise_s),
            Leg(
                desc_s,
                vrate_fpm=-(k.alt_ft - 2000.0) / desc_s * 60.0,
                accel_kt_s=-(k.gs_kt - 170.0) / desc_s,
            ),
        ]
        return Flight(icao, ident, kind, t0, elat, elon, float(k.alt_ft), k.gs_kt, trk, legs)
    trk = (edge_brg + 180.0 + float(rng.uniform(-45, 45))) % 360.0
    life = 2.0 * cfg.coverage_km * 1000.0 / (k.gs_kt * KT_MS) + 300.0
    legs = [Leg(life)]
    if rng.random() < 0.3:
        legs = benign.insert_legs(
            legs,
            life * float(rng.uniform(0.2, 0.6)),
            [Leg(float(rng.uniform(5, 20)), turn_rate_deg_s=float(rng.choice([-1.5, 1.5])))],
        )
    return Flight(icao, ident, "overflight", t0, elat, elon, float(k.alt_ft), k.gs_kt, trk, legs)


def _alive(f: Flight, duration: float) -> tuple[float, float]:
    return max(0.0, f.t0), min(duration, f.t_end)


def _add_events(
    flights: list[Flight],
    cfg: SynthConfig,
    profile: FieldProfile,
    rng: np.random.Generator,
    used: set[str],
) -> list[BenignEvent]:
    events: list[BenignEvent] = []
    taken: set[str] = set()
    for kind in cfg.events.types:
        if kind not in benign.EVENT_TYPES:
            raise ValueError(f"unknown benign event type {kind!r}; known: {benign.EVENT_TYPES}")
        for _ in range(cfg.events.per_type):
            pool = [
                f
                for f in flights
                if f.icao not in taken
                and _alive(f, cfg.duration_s)[1] - _alive(f, cfg.duration_s)[0] > 400
            ]
            if not pool:
                raise ValueError(f"no flight long enough for benign event {kind}")
            f = pool[int(rng.integers(len(pool)))]
            taken.add(f.icao)
            a, b = _alive(f, cfg.duration_s)
            te = round(float(rng.uniform(a + 30.0, b - 300.0)), 3)
            direction = float(rng.choice([-1.0, 1.0]))
            params: dict[str, object] = {}
            if kind in benign.LEG_EVENTS:
                new = benign.event_legs(kind, direction, f.alt_ft)
                f.legs = benign.insert_legs(f.legs, te - f.t0, new)
                t_end = te + sum(leg.duration_s for leg in new)
                params = {"direction": direction}
            elif kind == "dropout":
                t_end = te + round(float(rng.uniform(10.0, 90.0)), 3)
                f.options.dropouts.append((te, t_end))
            elif kind == "edge_of_coverage":
                f.options.reception_scale = 0.35
                te, t_end = a, b
                params = {"reception_scale": 0.35}
            elif kind == "integrity_dip":
                t_end = te + round(float(rng.uniform(60.0, 180.0)), 3)
                nic = max(0, (f.ident.identity.nic or 8) - 3)
                nacp = max(0, (f.ident.identity.nac_p or 9) - 3)
                f.options.integrity_dips.append((te, t_end, nic, nacp))
                params = {"nic": nic, "nac_p": nacp}
            else:  # close_pair
                lat, lon = destination(f.lat, f.lon, f.track_deg + 90.0, 1852.0)
                icao = new_icao(profile, rng, used)
                used.add(icao)
                twin = Flight(
                    icao,
                    Ident(new_callsign(profile, rng), profile.sample_identity(rng)),
                    f.kind,
                    f.t0,
                    lat,
                    lon,
                    f.alt_ft,
                    f.gs_kt,
                    f.track_deg,
                    list(f.legs),
                )
                flights.append(twin)
                taken.add(icao)
                te, t_end = a, b
                params = {"partner_icao": f.icao, "separation_m": 1852.0}
                f = twin
            events.append(
                BenignEvent(type=kind, icao=f.icao, t_start=te, t_end=t_end, params=params)
            )
    return events


@dataclass
class SynthResult:
    observations: list[Observation]
    events: list[BenignEvent]


def synthesize(cfg: SynthConfig, profile: FieldProfile, seed: int) -> SynthResult:
    rng = stream(seed, f"synth:{cfg.name}")
    rlat, rlon = _receiver(cfg)
    est_life = 2.0 * cfg.coverage_km * 1000.0 * 0.85 / (430.0 * KT_MS)
    horizon = 2.0 * est_life
    lam = cfg.mean_aircraft / est_life
    n = int(rng.poisson(lam * (cfg.duration_s + horizon)))
    kinds = list(cfg.mix)
    probs = np.asarray([cfg.mix[k] for k in kinds], dtype=float)
    used: set[str] = set()
    flights: list[Flight] = []
    for t0 in sorted(float(x) for x in rng.uniform(-horizon, cfg.duration_s, size=n)):
        kind = kinds[int(rng.choice(len(kinds), p=probs / probs.sum()))]
        f = make_flight(kind, round(t0, 3), cfg, profile, rng, used)
        if f.t_end > 0:
            flights.append(f)
    events = _add_events(flights, cfg, profile, rng, used)
    host = Host(src="sim", capabilities=SYNTH_CAPABILITIES, profile=profile)
    loss = PathLoss()
    obs: list[Observation] = []
    removed: dict[str, int] = {}
    for f in flights:
        frng = stream(seed, f"synth:{cfg.name}:{f.icao}")

        def rssi(s: object, r: np.random.Generator) -> float:
            return loss.sample(haversine_m(rlat, rlon, s.lat, s.lon), r)  # type: ignore[attr-defined]

        a, b = _alive(f, cfg.duration_s)
        obs.extend(
            emit(
                f.trajectory(),
                icao=f.icao,
                ident=f.ident,
                host=host,
                receiver=(rlat, rlon),
                rssi_fn=rssi,
                rng=frng,
                t_start=a,
                t_end=b,
                options=f.options,
            )
        )
        removed[f.icao] = f.options.dropout_removed
    events = [
        e.model_copy(update={"removed": removed.get(e.icao, 0)}) if e.type == "dropout" else e
        for e in events
    ]
    obs.sort(key=lambda o: (o.t, stable_hash(f"{o.icao}|{o.kind}|{o.t!r}")))
    obs = [_with_id(o, i) for i, o in enumerate(obs)]
    events.sort(key=lambda e: (e.t_start, e.icao, e.type))
    return SynthResult(obs, events)


def _with_id(o: Observation, i: int) -> Observation:
    d = o.to_json_dict()
    d["id"] = i
    return Observation.from_json_dict(d)


def events_json(events: list[BenignEvent]) -> str:
    return json.dumps([e.model_dump(mode="json") for e in events], indent=2, sort_keys=True) + "\n"


def write_synth(
    config_path: Path,
    seed: int,
    out: Path,
    *,
    gz: bool = False,
    events: list[str] | None = None,
    name: str | None = None,
) -> RecordingManifest:
    """Simulate and write a recording. ``events`` overrides the config's benign events."""
    data = config_path.read_bytes()
    cfg = SynthConfig.model_validate(tomllib.loads(data.decode("utf-8")))
    if events is not None:
        cfg = cfg.model_copy(update={"events": Events(types=events, per_type=cfg.events.per_type)})
    profile = load_profile((config_path.parent / cfg.profile).resolve())
    result = synthesize(cfg, profile, seed)
    manifest = write_recording(
        out,
        result.observations,
        name=name or f"{cfg.name}-s{seed}",
        source=SourceInfo(
            format="sim",
            file=config_path.name,
            sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
        ),
        converter_name="synth",
        converter_options={
            "seed": seed,
            "profile_sha256": profile.source_sha256,
            "events": ",".join(cfg.events.types),
        },
        pymodes_version=pkg_version("pyModeS"),
        receiver=cfg.receiver,
        synthetic=True,
        time=TimeInfo(
            kind="synthetic", synthetic_time=True, method="simulated event time from t=0"
        ),
        capabilities=set(SYNTH_CAPABILITIES),
        gz=gz,
    )
    (out / EVENTS_FILE).write_text(events_json(result.events), encoding="utf-8")
    return manifest


def read_events(rec_dir: Path) -> list[BenignEvent]:
    p = rec_dir / EVENTS_FILE
    if not p.exists():
        return []
    return [BenignEvent.model_validate(x) for x in json.loads(p.read_text("utf-8"))]


__all__ = ["SynthConfig", "load_config", "synthesize", "write_synth", "read_events"]
