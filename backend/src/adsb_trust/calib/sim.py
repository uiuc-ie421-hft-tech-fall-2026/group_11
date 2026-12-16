"""Made-up antennas: what each would record, when we know exactly where it is.

Aircraft stand at invented gates (and a few fly past). Every message leaves at a known time,
reaches each antenna after distance / speed of light, and is stamped by that antenna's own
clock, which starts at an arbitrary value, runs a little fast or slow, and wanders. Each antenna's
messages are written as a normal Beast capture, so the solver reads simulated and real data
through the same code. ``truth.json`` holds the answer; ``calibration.toml`` holds only what a
real user would know.

Simplifications: straight-line propagation with no reflections or terrain, the same size of timing
error everywhere, no signal levels (the Beast signal byte is 0, "no level"), and message loss that
does not depend on distance. Simulated accuracy is therefore a best case.

Sources:
    Message rates (surface position every 5 s +/- 0.2 s when stopped, identification every 10 s
    on the surface, acquisition squitter about every second): J. Sun, "The 1090 Megahertz
    Riddle", 2nd ed., 2021, https://mode-s.org/decode/. Clock model (offset, constant rate error,
    random walk of rate): D. W. Allan, "Time and Frequency (Time-Domain) Characterization,
    Estimation, and Prediction of Precision Clocks and Oscillators", IEEE Trans. UFFC 34(6),
    1987. Airport coordinates: FAA airport data for ORD and MDW, rounded. Gates, antennas,
    noise sizes and clock values are our own inventions.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from adsb_trust.calib.geo import C_M_S, LocalFrame, Vec
from adsb_trust.iq.traffic import (
    DEMO_FLEET,
    Flight,
    acquisition_squitter,
    identification,
    messages,
    surface_position_stopped,
)
from adsb_trust.wire.beast import MLAT_MASK, BeastFrame, encode_frame

CLOCK_HZ = 12e6
FT_M = 0.3048
HEIGHT_ERROR_M = 5.0  # how well the installer knows an antenna's height (our guess)
ORD = (41.9786, -87.9048)
MDW = (41.7860, -87.7524)
# level flight: over a long capture the demo climbs and descents would leave the valid range
LEVEL_FLEET = tuple(replace(f, vrate_fpm=0.0) for f in DEMO_FLEET)


@dataclass(frozen=True)
class SimAntenna:
    """``enu_m`` is metres east, north and up of the reference antenna (the first one)."""

    name: str
    enu_m: tuple[float, float, float]
    clock_offset_s: float = 0.0
    clock_ppm: float = 0.0
    receive_prob: float = 0.8


@dataclass(frozen=True)
class SimConfig:
    reference: tuple[float, float, float]  # lat, lon, height above the ellipsoid (m)
    antennas: tuple[SimAntenna, ...]
    gates: tuple[tuple[float, float], ...]
    ground_alt_m: float
    flights: tuple[Flight, ...] = LEVEL_FLEET
    seconds: float = 600.0
    timing_noise_s: float = 50e-9  # random, per message (readsb: 24-44 ns, docs/calibration.md)
    path_error_s: float = 50e-9  # fixed, per antenna and aircraft (signal level, reflections)
    position_error_m: float = 3.0  # fixed error of each parked aircraft's reported position
    clock_wander: float = 1e-10  # random walk of clock rate, per square root of a second
    shared_clock: bool = False  # all antennas on one clock: only a fixed delay differs
    seed: int = 0


def ring_of_gates(
    centre: tuple[float, float], count: int, seed: int, radius_m: float = 900.0
) -> list[tuple[float, float]]:
    """Invented gates scattered 30-100% of ``radius_m`` from ``centre``."""
    rng = np.random.default_rng([seed, count])
    frame = LocalFrame(*centre, 0.0)
    out = []
    for k in range(count):
        angle = 2 * math.pi * (k + rng.uniform(-0.3, 0.3)) / count
        r = radius_m * rng.uniform(0.3, 1.0)
        lat, lon, _ = frame.geodetic(np.array([r * math.sin(angle), r * math.cos(angle), 0.0]))
        out.append((lat, lon))
    return out


def scenario(name: str, gates: int = 12, seed: int = 0) -> SimConfig:
    """``airport``: antennas around O'Hare. ``downtown``: antennas near Willis Tower."""
    clocks = [(0.0, 0.0), (412.7, 1.8), (95310.2, -2.4), (7.05, 0.6)]
    if name == "airport":
        reference = (ORD[0] - 0.012, ORD[1] + 0.004, 200.0)
        places = [(0, 0, 0), (1500, 900, 12), (-1200, 2100, -8), (300, 2600, 20)]
        where = ring_of_gates(ORD, gates, seed)
    elif name == "downtown":
        reference = (41.8789, -87.6359, 600.0)
        places = [(0, 0, 0), (900, 400, -250), (-700, 1100, -300), (200, -1500, -350)]
        half = gates // 2
        where = ring_of_gates(ORD, gates - half, seed) + ring_of_gates(MDW, half, seed)
    else:
        raise ValueError(f"unknown scenario {name!r} (airport or downtown)")
    ants = tuple(
        SimAntenna(f"A{i}", (float(e), float(n), float(u)), off, ppm)
        for i, ((e, n, u), (off, ppm)) in enumerate(zip(places, clocks, strict=True))
    )
    return SimConfig(reference, ants, tuple(where), ground_alt_m=170.0, seed=seed)


@dataclass(frozen=True)
class Emission:
    t: float
    payload: bytes
    place: Vec  # ENU metres
    who: int


def _emissions(cfg: SimConfig, frame: LocalFrame) -> tuple[list[Emission], list[dict[str, object]]]:
    rng = np.random.default_rng([cfg.seed, 1])
    out: list[Emission] = []
    parked: list[dict[str, object]] = []
    for k, (lat, lon) in enumerate(cfg.gates):
        icao = 0xDE0100 + k  # DE....: no registered aircraft (see iq/traffic.py)
        place = frame.enu(lat, lon, cfg.ground_alt_m)
        err = rng.normal(0.0, cfg.position_error_m, 2)
        said_lat, said_lon, _ = LocalFrame(lat, lon, 0.0).geodetic(np.array([*err, 0.0]))
        parked.append({"icao": f"{icao:06x}", "lat": lat, "lon": lon, "error_en_m": list(err)})
        surf = [
            bytes.fromhex(surface_position_stopped(icao, said_lat, said_lon, odd))
            for odd in (False, True)
        ]
        ident = bytes.fromhex(identification(icao, f"SYNG{k:03d}"))
        squit = bytes.fromhex(acquisition_squitter(icao))
        for kinds, period, jitter in (
            (surf, 5.0, 0.2),
            ([ident], 10.0, 0.2),
            ([squit], 1.0, 0.2),
        ):
            t, n = rng.uniform(0, period), 0
            while t < cfg.seconds:
                out.append(Emission(t, kinds[n % len(kinds)], place, k))
                t += period + rng.uniform(-jitter, jitter)
                n += 1
    by_icao = {f"{f.icao:06x}": f for f in cfg.flights}
    for m in messages(cfg.flights, cfg.seconds, 0.0, rng):
        lat, lon, alt_ft = by_icao[m.icao].at(m.t)
        who = len(cfg.gates) + list(by_icao).index(m.icao)
        out.append(Emission(m.t, bytes.fromhex(m.hex), frame.enu(lat, lon, alt_ft * FT_M), who))
    out.sort(key=lambda e: e.t)
    return out, parked


def _wander(cfg: SimConfig, index: int) -> tuple[Vec, Vec]:
    """Clock error from a random walk of rate, on a 1 s grid."""
    rng = np.random.default_rng([cfg.seed, 2, 0 if cfg.shared_clock else index])
    grid = np.arange(0.0, cfg.seconds + 2.0)
    rate = np.cumsum(rng.normal(0.0, cfg.clock_wander, len(grid)))
    return grid, np.cumsum(rate) - rate


@dataclass(frozen=True)
class SimResult:
    captures: dict[str, bytes]
    truth: dict[str, object]


def simulate(cfg: SimConfig) -> SimResult:
    """Beast bytes per antenna, and the truth."""
    if not cfg.antennas or cfg.antennas[0].enu_m != (0.0, 0.0, 0.0):
        raise ValueError("the first antenna is the reference and must be at (0, 0, 0)")
    frame = LocalFrame(*cfg.reference)
    sent, parked = _emissions(cfg, frame)
    times = np.array([e.t for e in sent])
    places = np.array([e.place for e in sent])
    who = np.array([e.who for e in sent])
    captures: dict[str, bytes] = {}
    antennas: list[dict[str, object]] = []
    for i, ant in enumerate(cfg.antennas):
        rng = np.random.default_rng([cfg.seed, 3, i])
        ppm = cfg.antennas[0].clock_ppm if cfg.shared_clock else ant.clock_ppm
        arrive = times + np.linalg.norm(places - np.array(ant.enu_m), axis=1) / C_M_S
        local = ant.clock_offset_s + arrive * (1 + ppm * 1e-6) + np.interp(arrive, *_wander(cfg, i))
        local += rng.normal(0.0, cfg.timing_noise_s, len(local))
        errors = np.random.default_rng([cfg.seed, 5, i])
        local += errors.normal(0.0, cfg.path_error_s, len(cfg.gates) + len(cfg.flights))[who]
        heard = rng.random(len(local)) < ant.receive_prob
        ticks = np.round(local * CLOCK_HZ).astype(np.int64)
        order = [j for j in np.argsort(ticks, kind="stable") if heard[j]]
        captures[ant.name] = b"".join(
            encode_frame(
                BeastFrame(
                    0x33 if len(sent[j].payload) == 14 else 0x32,
                    int(ticks[j]) & MLAT_MASK,
                    0,
                    sent[j].payload,
                )
            )
            for j in order
        )
        lat, lon, alt = frame.geodetic(np.array(ant.enu_m))
        antennas.append({**asdict(ant), "lat": lat, "lon": lon, "alt_m": alt, "heard": len(order)})
    truth: dict[str, object] = {
        "synthetic": True,
        "antennas": antennas,
        "parked": parked,
        "messages_sent": len(sent),
        "ground_alt_m": cfg.ground_alt_m,
        "seconds": cfg.seconds,
        "timing_noise_s": cfg.timing_noise_s,
        "path_error_s": cfg.path_error_s,
        "position_error_m": cfg.position_error_m,
        "clock_wander": cfg.clock_wander,
        "shared_clock": cfg.shared_clock,
        "seed": cfg.seed,
    }
    return SimResult(captures, truth)


def config_toml(cfg: SimConfig) -> str:
    """What a real user would write down: the surveyed antenna, rough heights, file names."""
    ref, *others = cfg.antennas
    lat, lon, alt = cfg.reference
    lines = [
        "# Synthetic data from `adsbt calib sim`. The answer is in truth.json.",
        f"ground_alt_m = {cfg.ground_alt_m}  # height of the parked aircraft above the ellipsoid",
        f"shared_clock = {str(cfg.shared_clock).lower()}",
        "",
        "[reference]",
        f'name = "{ref.name}"',
        f'capture = "{ref.name}.beast"',
        f"lat = {lat}",
        f"lon = {lon}",
        f"alt_m = {alt}",
    ]
    rng = np.random.default_rng([cfg.seed, 4])
    frame = LocalFrame(*cfg.reference)
    for a in others:
        measured = frame.geodetic(np.array(a.enu_m))[2] + rng.normal(0.0, HEIGHT_ERROR_M)
        lines += ["", "[[antenna]]", f'name = "{a.name}"', f'capture = "{a.name}.beast"']
        lines += [f"alt_m = {measured:.1f}", f"alt_sigma_m = {HEIGHT_ERROR_M}"]
    return "\n".join(lines) + "\n"


def write_sim(cfg: SimConfig, out: Path) -> SimResult:
    result = simulate(cfg)
    out.mkdir(parents=True, exist_ok=True)
    for name, data in result.captures.items():
        (out / f"{name}.beast").write_bytes(data)
    (out / "calibration.toml").write_text(config_toml(cfg), "utf-8")
    (out / "truth.json").write_text(
        json.dumps(result.truth, indent=2, sort_keys=True) + "\n", "utf-8"
    )
    return result
