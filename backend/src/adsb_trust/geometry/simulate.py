"""Made-up IQ from antennas at known places hearing made-up aircraft flying around them.

Each antenna hears each burst later by its distance to the aircraft over the speed of light, and
turned in phase by the same distance in wavelengths, plus the antenna's own fixed offset (cables).
Distances are exact, in the local east-north-up frame, so the plane-wave model of ``frame.py`` is
checked against something it does not assume. ``truth.json`` holds the antennas and the flights;
``drift.toml`` measures the recordings with ``adsbt geometry measure``.

All aircraft are made up: addresses DE02xx (no registered aircraft starts DE, see
``iq/traffic.py``), callsigns SYN2xx, and the manifests say synthetic.

Sources:
    Messages and flights: ``iq/traffic.py``. Burst shape and receiver filter: ``drift/simulate.py``.
    Propagation delay and phase over a distance: Van Trees, "Optimum Array Processing", 2002,
    chapter 2 (see ``frame.py``). Places, speeds and noise sizes are our own inventions.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from adsb_trust.drift.simulate import radio_burst
from adsb_trust.geometry.frame import C_M_S, FT, WAVELENGTH_M, Vec, enu
from adsb_trust.iq.files import samples_file, write_manifest
from adsb_trust.iq.formats import IqFormat, from_complex
from adsb_trust.iq.synth import BURST_US
from adsb_trust.iq.traffic import Flight, messages
from adsb_trust.schema.iq import IqOrigin

ORD_SITE: Vec = (41.9786, -87.9048, 204.8)  # O'Hare, rounded; 672 ft elevation (FAA airport data)
GAP_S = 20e-6  # between bursts, so that no two overlap


@dataclass(frozen=True)
class Antenna:
    name: str
    offset_m: Vec  # east, north, up from the site
    phase_deg: float = 0.0  # cables and electronics


@dataclass(frozen=True)
class GeoSimConfig:
    # rx2 about 3 m (10 ft) from rx1, like the real pair; the direction is made up
    antennas: tuple[Antenna, ...] = (
        Antenna("rx1", (0.0, 0.0, 0.0)),
        Antenna("rx2", (2.4, -1.8, 0.3), 40.0),
    )
    site: Vec = ORD_SITE
    planes: int = 6
    seconds: float = 30.0
    amplitude: float = 0.2
    noise_rms: float = 0.005
    fmt: IqFormat = "uc8"
    seed: int = 0
    fleet: tuple[Flight, ...] = field(default=())  # empty: made from the seed


def fleet(cfg: GeoSimConfig) -> tuple[Flight, ...]:
    """Aircraft 8 to 60 km away in every direction, at 2,000 to 30,000 ft."""
    if cfg.fleet:
        return cfg.fleet
    rng = np.random.default_rng([cfg.seed, 10])
    out = []
    for k in range(cfg.planes):
        r_m, bearing = rng.uniform(8e3, 60e3), rng.uniform(0, 2 * math.pi)
        lat = cfg.site[0] + r_m * math.cos(bearing) / 111_195.0
        lon = cfg.site[1] + r_m * math.sin(bearing) / (111_195.0 * math.cos(math.radians(lat)))
        out.append(
            Flight(
                0xDE0200 + k,
                f"SYN2{k:02d}",
                lat,
                lon,
                float(rng.uniform(2000, 30000)),
                float(rng.uniform(150, 450)),
                float(rng.uniform(0, 360)),
            )
        )
    return tuple(out)


def _write(folder: Path, cfg: GeoSimConfig, pieces: list[tuple[int, np.ndarray]], a: int) -> None:
    rate = 2.4e6
    total, step = int(cfg.seconds * rate), int(rate)
    noise = np.random.default_rng([cfg.seed, 3, a])
    pieces.sort(key=lambda p: p[0])
    at = 0
    with (folder / samples_file(cfg.fmt)).open("wb") as f:
        live: list[tuple[int, np.ndarray]] = []
        for c0 in range(0, total, step):
            n = min(step, total - c0)
            z = noise.normal(0, cfg.noise_rms, n) + 1j * noise.normal(0, cfg.noise_rms, n)
            while at < len(pieces) and pieces[at][0] < c0 + n:
                live.append(pieces[at])
                at += 1
            rest = []
            for first, s in live:
                lo, hi = max(first, c0), min(first + len(s), c0 + n)
                if hi > lo:
                    z[lo - c0 : hi - c0] += s[lo - first : hi - first]
                if first + len(s) > c0 + n:
                    rest.append((first, s))
            live = rest
            f.write(from_complex(z, cfg.fmt)[0])


def write_geo_sim(cfg: GeoSimConfig, out: Path) -> list[Path]:
    """One IQ recording folder per antenna, plus truth.json and drift.toml."""
    rate = 2.4e6
    flights = fleet(cfg)
    rng = np.random.default_rng([cfg.seed, 1])
    sent = messages(flights, cfg.seconds - 0.01, 0.005, rng)
    by_icao = {f"{f.icao:06x}": (k, f) for k, f in enumerate(flights)}
    level = cfg.amplitude * 10 ** (rng.uniform(-6, 0, len(flights)) / 20)
    carrier = rng.uniform(-50e3, 50e3, len(flights))  # transponders are never exactly on 1090 MHz
    pieces: list[list[tuple[int, np.ndarray]]] = [[] for _ in cfg.antennas]
    free_at = 0.0
    kept = 0
    for m in sent:
        if m.t < free_at:
            continue
        free_at = m.t + BURST_US * 1e-6 + GAP_S
        kept += 1
        k, f = by_icao[m.icao]
        lat, lon, alt_ft = f.at(m.t - 0.005)
        p = enu(cfg.site, lat, lon, alt_ft * FT)
        r0 = math.dist(p, (0.0, 0.0, 0.0))
        for a, ant in enumerate(cfg.antennas):
            extra_m = math.dist(p, ant.offset_m) - r0  # further away: later, and behind in phase
            first, env = radio_burst(m.hex, m.t + extra_m / C_M_S, rate)
            t_k = (first + np.arange(len(env))) / rate
            angle = (
                math.radians(ant.phase_deg)
                - 2 * math.pi * extra_m / WAVELENGTH_M
                + 2 * math.pi * carrier[k] * (t_k - m.t)
            )
            pieces[a].append((first, level[k] * env * np.exp(1j * angle)))
    folders = []
    for a, ant in enumerate(cfg.antennas):
        folder = out / ant.name
        folder.mkdir(parents=True, exist_ok=True)
        _write(folder, cfg, pieces[a], a)
        write_manifest(
            folder,
            name=ant.name,
            fmt=cfg.fmt,
            sample_rate_hz=rate,
            center_freq_hz=1090e6,
            synthetic=True,
            origin=IqOrigin(kind="synthetic", note="adsbt geometry sim; see ../truth.json"),
        )
        (out / f"{ant.name}.toml").write_text(
            f'[source]\nkind = "file"\n[file]\npath = "{ant.name}"\nspeed = 0\n', "utf-8"
        )
        folders.append(folder)
    truth = {
        "synthetic": True,
        "site": list(cfg.site),
        "antennas": [asdict(a) for a in cfg.antennas],
        "flights": [asdict(f) for f in flights],
        "bursts": kept,
        "seconds": cfg.seconds,
        "seed": cfg.seed,
    }
    (out / "truth.json").write_text(json.dumps(truth, indent=2, sort_keys=True) + "\n", "utf-8")
    lines = [
        "# Synthetic, from `adsbt geometry sim`. The answer is in truth.json.",
        f'reference = "{cfg.antennas[0].name}"',
        "",
        "[location]",
        f"lat = {cfg.site[0]}",
        f"lon = {cfg.site[1]}",
    ]
    for ant in cfg.antennas:
        lines += ["", "[[stream]]", f'name = "{ant.name}"', f'source = "{ant.name}.toml"']
    (out / "drift.toml").write_text("\n".join(lines) + "\n", "utf-8")
    return folders
