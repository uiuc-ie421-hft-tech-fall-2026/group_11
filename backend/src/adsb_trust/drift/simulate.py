"""Made-up IQ from several antennas hearing the same parked aircraft, with known drift.

Every antenna hears each aircraft with its own fixed phase and level (that depends on where the
antenna is), and on top of that the whole antenna drifts in phase, gain and time by a known amount
per minute. ``truth.json`` holds the drift; the recordings are normal IQ recordings.

Each antenna can also sit on a receiver with its own clock (``SimClock``). Antennas of one ``box``
share a sample clock and an oscillator; another box started recording at another moment, samples a
little fast or slow, tunes a little off 1090 MHz, and every antenna can have its own cable. A burst
that reaches an antenna at true time t is found at nominal time

    (t + cable) * (1 + rate_ppm / 1e6) + start_offset

in its file, turned in phase by the oscillator (lo_offset_hz) and the cable, and by a fixed
``phase_deg`` of the antenna's own electronics. With all clocks left at their defaults the
recordings are exactly as before.

With ``positions`` (one latitude, longitude and height per antenna) the antennas and the parked
aircraft are placed for real: a burst reaches each antenna after its own distance divided by the
speed of light, turned in phase by the same distance at 1090 MHz. Without positions each antenna
hears each aircraft with a random fixed phase, as before. ``truth.json`` then also gives each
antenna's true time and phase offset from rx1 (cable and electronics), for the offset solver.

Sources:
    Waveform: ``iq/synth.py``. Messages: ``iq/traffic.py``. A drifting receiver changes all
    aircraft alike: complex baseband model, e.g. T. S. Rappaport, "Wireless Communications",
    2nd ed., 2002, chapter 5. Aircraft places and noise sizes are our own inventions.
    Clock model: a sample clock off by some parts per million and a local oscillator off by some
    hertz, as in multilateration receivers, e.g. G. Galati et al., "Wide area surveillance using
    SSR Mode S multilateration", 2006 (clock offset and skew between receivers). A delay of tau at
    radio frequency f turns the baseband signal by -2*pi*f*tau: the narrowband model in Rappaport,
    chapter 5. Pluto crystal tolerance (about 25 ppm): Analog Devices ADALM-PLUTO hardware notes.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from adsb_trust.drift.config import AddedDrift
from adsb_trust.drift.geometry import CARRIER_HZ, C, Place, distance, to_enu
from adsb_trust.iq.files import samples_file, write_manifest
from adsb_trust.iq.formats import IqFormat, from_complex
from adsb_trust.iq.synth import BURST_US, burst_envelope
from adsb_trust.iq.traffic import acquisition_squitter, surface_position_stopped
from adsb_trust.schema.iq import IqOrigin

ORD = (41.9786, -87.9048)  # O'Hare, rounded (FAA airport data)
NO_DRIFT = AddedDrift()
OVERSAMPLE = 10
MARGIN = 8  # samples kept on each side for the filter's ringing


@dataclass(frozen=True)
class SimClock:
    """The receiver an antenna sits on, and its cable. Antennas of one box share the first three."""

    box: str = "main"
    start_offset_s: float = 0.0  # where true time 0 falls in this box's file, in seconds
    rate_ppm: float = 0.0  # the box samples this many parts per million fast
    lo_offset_hz: float = 0.0  # the box tunes this far above 1090 MHz
    cable_ns: float = 0.0  # extra delay of this antenna's cable
    phase_deg: float = 0.0  # fixed phase of this antenna's own electronics

    def file_time(self, t: float) -> float:
        """Where a burst that reaches the antenna at true time t is in the file (nominal s)."""
        return (t + self.cable_ns * 1e-9) * (1 + self.rate_ppm * 1e-6) + self.start_offset_s


PERFECT = SimClock()


@dataclass(frozen=True)
class SimConfig:
    drifts: tuple[AddedDrift, ...] = (NO_DRIFT, AddedDrift(30.0, 0.5, 20.0))  # one per antenna
    planes: int = 4
    seconds: float = 60.0
    messages_per_s: float = 4.0  # per aircraft; more than real, to keep files short
    amplitude: float = 0.2
    noise_rms: float = 0.005
    fmt: IqFormat = "uc8"
    seed: int = 0
    clocks: tuple[SimClock, ...] = ()  # one per antenna; empty: all antennas on one perfect box
    positions: tuple[Place, ...] = ()  # one per antenna (lat, lon, height m); empty: no geometry
    ground_alt_m: float = 200.0  # height of the parked aircraft (O'Hare is about 200 m up)


def plane_place(k: int) -> tuple[float, float]:
    """Where aircraft ``k`` is parked: a ring about 450 m around O'Hare's reference point."""
    return float(ORD[0] + 0.004 * np.cos(2.4 * k)), float(ORD[1] + 0.005 * np.sin(2.4 * k))


def delays(cfg: SimConfig) -> np.ndarray:
    """Seconds from each aircraft to each antenna, [antenna, aircraft]; zeros without positions."""
    out = np.zeros((len(cfg.drifts), cfg.planes))
    if not cfg.positions:
        return out
    if len(cfg.positions) != len(cfg.drifts):
        raise ValueError(f"{len(cfg.positions)} positions for {len(cfg.drifts)} antennas")
    origin = cfg.positions[0]
    for k in range(cfg.planes):
        plane = to_enu((*plane_place(k), cfg.ground_alt_m), origin)
        for a, pos in enumerate(cfg.positions):
            out[a, k] = distance(plane, to_enu(pos, origin)) / C
    return out


def true_offsets(cfg: SimConfig) -> dict[str, dict[str, float]]:
    """Each antenna's time (ns) and phase (deg) offset from rx1: its cable and electronics."""
    clocks = clocks_of(cfg)
    first = clocks[0]
    out = {}
    for a, c in enumerate(clocks[1:], start=2):
        ns = c.cable_ns - first.cable_ns
        deg = -360 * CARRIER_HZ * ns * 1e-9 + c.phase_deg - first.phase_deg
        out[f"rx{a}"] = {"time_ns": ns, "phase_deg": (deg + 180) % 360 - 180}
    return out


def clocks_of(cfg: SimConfig) -> tuple[SimClock, ...]:
    """One clock per antenna, checked: antennas of one box must agree on its clock."""
    clocks = cfg.clocks or (PERFECT,) * len(cfg.drifts)
    if len(clocks) != len(cfg.drifts):
        raise ValueError(f"{len(clocks)} clocks for {len(cfg.drifts)} antennas")
    boxes: dict[str, SimClock] = {}
    for c in clocks:
        first = boxes.setdefault(c.box, c)
        same = (first.start_offset_s, first.rate_ppm, first.lo_offset_hz)
        if (c.start_offset_s, c.rate_ppm, c.lo_offset_hz) != same:
            raise ValueError(
                f"antennas of box {c.box!r} must share start_offset_s, rate_ppm and lo_offset_hz"
            )
    return clocks


@dataclass(frozen=True)
class Burst:
    t: float
    plane: int
    hex: str


def icao_of(plane: int) -> int:
    return 0xDE0100 + plane  # DE....: no registered aircraft (see iq/traffic.py)


def schedule(cfg: SimConfig) -> list[Burst]:
    """Evenly mixed surface positions and squitters, never two at once."""
    rng = np.random.default_rng([cfg.seed, 1])
    frames = []
    for k in range(cfg.planes):
        lat, lon = plane_place(k)
        frames.append(
            [
                surface_position_stopped(icao_of(k), lat, lon, odd=False),
                surface_position_stopped(icao_of(k), lat, lon, odd=True),
                acquisition_squitter(icao_of(k)),
            ]
        )
    slot = 1 / (cfg.messages_per_s * cfg.planes)
    out = []
    for i in range(int((cfg.seconds - 0.01) / slot)):
        k, n = i % cfg.planes, i // cfg.planes
        t = 0.005 + i * slot + rng.uniform(0, max(slot - 2 * BURST_US * 1e-6, 0.0))
        out.append(Burst(t, k, frames[k][n % 3]))
    return out


def radio_burst(hexstr: str, t: float, rate: float) -> tuple[int, np.ndarray]:
    """A burst as a radio delivers it: low-passed to the sample rate before sampling.

    Without the low-pass, a shift by part of a sample would also change the burst's shape and
    strength, which a real receiver's filter prevents.
    """
    first, env = burst_envelope(hexstr, t, rate * OVERSAMPLE)
    start = first // OVERSAMPLE - MARGIN
    n = len(env) // OVERSAMPLE + 2 * MARGIN + 2
    n += n % 2
    fine = np.zeros(n * OVERSAMPLE)
    at = first - start * OVERSAMPLE
    fine[at : at + len(env)] = env
    spectrum = np.fft.fft(fine)
    kept = np.concatenate([spectrum[: n // 2], spectrum[-(n // 2) :]])
    return start, np.fft.ifft(kept) / OVERSAMPLE


def write_sim(cfg: SimConfig, out: Path, rate: float = 2.4e6) -> list[Path]:
    """One IQ recording folder per antenna (rx1, rx2, ...), plus truth.json and drift.toml."""
    bursts = schedule(cfg)
    clocks = clocks_of(cfg)
    rng = np.random.default_rng([cfg.seed, 2])
    ants = len(cfg.drifts)
    phase = rng.uniform(-np.pi, np.pi, (ants, cfg.planes))
    level = cfg.amplitude * 10 ** (rng.uniform(-4, 0, (ants, cfg.planes)) / 20)
    travel = delays(cfg)
    if cfg.positions:  # the phase comes from the distance, not from chance
        phase = -2 * np.pi * CARRIER_HZ * travel
    carrier = rng.uniform(-50e3, 50e3, cfg.planes)  # transponders are never exactly on 1090 MHz
    total, step = int(cfg.seconds * rate), int(rate)
    folders = [out / f"rx{a + 1}" for a in range(ants)]
    for a, (folder, d, clock) in enumerate(zip(folders, cfg.drifts, clocks, strict=True)):
        folder.mkdir(parents=True, exist_ok=True)
        # (time in this file, burst), in file order; bursts outside the file are not heard
        heard = [(clock.file_time(b.t + travel[a, b.plane]), b) for b in bursts]
        heard = [(t, b) for t, b in heard if 0 <= t * rate < total]
        cable_turn = -2 * np.pi * 1090e6 * clock.cable_ns * 1e-9 + np.radians(clock.phase_deg)
        noise = np.random.default_rng([cfg.seed, 3, a])
        with (folder / samples_file(cfg.fmt)).open("wb") as f:
            spill: list[tuple[int, np.ndarray]] = []
            at = 0
            for c0 in range(0, total, step):
                n = min(step, total - c0)
                z = noise.normal(0, cfg.noise_rms, n) + 1j * noise.normal(0, cfg.noise_rms, n)
                while at < len(heard) and heard[at][0] * rate < c0 + n:
                    t_file, b = heard[at]
                    at += 1
                    minutes = b.t / 60
                    first, env = radio_burst(
                        b.hex, t_file + d.time_ns_per_min * minutes * 1e-9, rate
                    )
                    k = first + np.arange(len(env))
                    into = k / rate - t_file  # seconds since the burst began
                    angle = (
                        phase[a, b.plane]
                        + np.radians(d.phase_deg_per_min * minutes)
                        + 2 * np.pi * carrier[b.plane] * into
                        - 2 * np.pi * clock.lo_offset_hz * (b.t + into)
                        + cable_turn
                    )
                    gain = level[a, b.plane] * 10 ** (d.gain_db_per_min * minutes / 20)
                    spill.append((first, gain * env * np.exp(1j * angle)))
                rest = []
                for first, s in spill:
                    lo, hi = max(first, c0), min(first + len(s), c0 + n)
                    if hi > lo:
                        z[lo - c0 : hi - c0] += s[lo - first : hi - first]
                    if first + len(s) > c0 + n:
                        rest.append((first, s))
                spill = rest
                f.write(from_complex(z, cfg.fmt)[0])
        write_manifest(
            folder,
            name=folder.name,
            fmt=cfg.fmt,
            sample_rate_hz=rate,
            center_freq_hz=1090e6,
            synthetic=True,
            origin=IqOrigin(kind="synthetic", note="adsbt drift sim; see ../truth.json"),
        )
        (out / f"{folder.name}.toml").write_text(
            f'[source]\nkind = "file"\n[file]\npath = "{folder.name}"\nspeed = 0\n', "utf-8"
        )
    truth = {
        "synthetic": True,
        "config": asdict(cfg) | {"clocks": [asdict(c) for c in clocks]},
        "bursts": len(bursts),
    }
    if cfg.positions:
        truth["offsets_vs_rx1"] = true_offsets(cfg)
    (out / "truth.json").write_text(json.dumps(truth, indent=2, sort_keys=True) + "\n", "utf-8")
    lines = [
        "# Synthetic, from `adsbt drift sim`. The answer is in truth.json.",
        'reference = "rx1"',
    ]
    lines += ["", "[location]", f"lat = {ORD[0]}", f"lon = {ORD[1]}"]
    lines += ["", "[drift]", "window_s = 10", "baseline_s = 10", "min_stop_s = 5"]
    if any(c.box != PERFECT.box for c in clocks):
        lines.append('align = "arrival_time"  # another receiver: line its clock up')
    if cfg.positions:
        lines.append(f"ground_alt_m = {cfg.ground_alt_m}")
    for a, (folder, clock) in enumerate(zip(folders, clocks, strict=True)):
        lines += ["", "[[stream]]", f'name = "{folder.name}"', f'source = "{folder.name}.toml"']
        if clock.box != PERFECT.box:
            lines.append(f'sync_group = "{clock.box}"')
        if cfg.positions:
            lat, lon, alt = cfg.positions[a]
            lines.append(f"position = [{lat:.9f}, {lon:.9f}, {alt:.3f}]")
    (out / "drift.toml").write_text("\n".join(lines) + "\n", "utf-8")
    return folders
