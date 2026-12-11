"""Synthetic ADS-B IQ: known messages written as radio samples, for testing the pipeline.

Real IQ recordings are large and we cannot know exactly which messages are in them. A
synthetic file has a known answer: ``truth.jsonl`` lists the start time and hex of every
burst, so a test can run the file through the decoder and check that every message came out.
By default the traffic is not realistic (a few repeated frames, no aircraft motion); it
exercises the signal path only. With a fleet (``traffic``, see :mod:`adsb_trust.iq.traffic`),
made-up aircraft fly straight lines and truth.jsonl also gives each position message's true
position. Files are flagged ``synthetic`` in their manifest.

The signal model follows the 1090 MHz Extended Squitter waveform: an 8 µs preamble with
0.5 µs pulses starting at 0, 1.0, 3.5 and 4.5 µs, then 112 data bits of 1 µs each, with
the pulse in the first half of the bit for a 1 and in the second half for a 0
(pulse-position modulation). Each output sample holds the exact average of the ideal pulse
envelope over its sampling interval (a box filter), the burst sits on a carrier offset with
a random phase, and white Gaussian noise is added to I and Q. Everything is drawn from
seeded NumPy generators, so the same settings and seed give byte-identical output.

Sources:
    J. Sun, The 1090 Megahertz Riddle, 2nd ed., TU Delft OPEN Publishing, 2021,
    https://mode-s.org/decode/ (preamble timing, PPM bits, the four example frames);
    pyModeS 3.7.0 decode() for the CRC check of the frames we transmit (CREDITS.md);
    planning spike of 2026-12-10 (.planning/research/PIPELINE.md section 4), where this
    model decoded 2669/2669 bursts in readsb.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyModeS
from numpy.typing import NDArray

from adsb_trust.iq.files import samples_file, write_manifest
from adsb_trust.iq.formats import IqFormat, from_complex
from adsb_trust.iq.traffic import Flight, messages
from adsb_trust.schema.iq import IqManifest, IqOrigin, SynthInfo

#: Worked examples from Sun, "The 1090 Megahertz Riddle": identification, two airborne
#: positions (an even/odd pair) and a velocity message. All have valid CRC.
TEXTBOOK_FRAMES: tuple[str, ...] = (
    "8D4840D6202CC371C32CE0576098",
    "8D40621D58C382D690C8AC2863A7",
    "8D40621D58C386435CC412692AD6",
    "8D485020994409940838175B284F",
)

PREAMBLE_US = (0.0, 1.0, 3.5, 4.5)
PULSE_US = 0.5
DATA_START_US = 8.0
BURST_US = 120.0  # 8 µs preamble + 112 bits


@dataclass(frozen=True)
class SynthConfig:
    seconds: float = 2.0
    sample_rate_hz: float = 2.4e6
    frames: Sequence[str] = field(default_factory=lambda: TEXTBOOK_FRAMES)
    rate_per_s: float = 300.0  # mean bursts per second (Poisson-like spacing)
    min_gap_us: float = 150.0  # space between the end of one burst and the next start
    amplitude: float = 0.3  # pulse amplitude, fraction of full scale
    noise_rms: float = 0.007  # per I or Q, fraction of full scale
    carrier_offset_hz: float = 20e3
    fmt: IqFormat = "sc16q11"
    seed: int = 0
    lead_in_s: float = 1e-3  # quiet time before the first burst
    traffic: Sequence[Flight] = ()  # moving aircraft instead of the repeated ``frames``


@dataclass(frozen=True)
class Burst:
    t: float  # start of the preamble, seconds from the first sample
    hex: str
    truth: dict[str, object] | None = None  # what the message says (traffic mode only)


def check_frames(frames: Sequence[str]) -> list[str]:
    out = []
    for h in frames:
        h = h.strip().upper()
        if len(h) != 28:
            raise ValueError(f"{h}: only 112-bit (28 hex digit) frames are supported")
        if not pyModeS.decode(h).get("crc_valid"):
            raise ValueError(f"{h}: CRC is not valid")
        out.append(h)
    if not out:
        raise ValueError("no frames to transmit")
    return out


def _traffic_schedule(cfg: SynthConfig, rng: np.random.Generator) -> list[Burst]:
    """Fleet messages; a message that would overlap the previous one is sent a little later
    (as a transponder's random jitter would), so every burst can be decoded."""
    gap = (BURST_US + cfg.min_gap_us) * 1e-6
    end = cfg.seconds - (BURST_US + 10.0) * 1e-6
    bursts: list[Burst] = []
    last = -1.0
    for m in messages(cfg.traffic, end, cfg.lead_in_s, rng):
        t = max(m.t, last + gap)
        if t >= end:
            break
        truth: dict[str, object] = {"icao": m.icao, "kind": m.kind}
        if m.lat is not None and m.lon is not None:
            truth |= {"lat": round(m.lat, 6), "lon": round(m.lon, 6), "alt_ft": m.alt_ft}
        bursts.append(Burst(round(t, 9), m.hex, truth))
        last = t
    return bursts


def schedule(cfg: SynthConfig, rng: np.random.Generator) -> list[Burst]:
    if cfg.traffic:
        return _traffic_schedule(cfg, rng)
    frames = check_frames(cfg.frames)
    bursts: list[Burst] = []
    t = cfg.lead_in_s
    end = cfg.seconds - (BURST_US + 10.0) * 1e-6
    k = 0
    spacing = 1.0 / cfg.rate_per_s
    while t < end:
        bursts.append(Burst(round(t, 9), frames[k % len(frames)]))
        k += 1
        t += (BURST_US + cfg.min_gap_us) * 1e-6 + rng.exponential(spacing)
    return bursts


def _pulse_starts_us(hexmsg: str) -> NDArray[np.float64]:
    bits = np.unpackbits(np.frombuffer(bytes.fromhex(hexmsg), dtype=np.uint8))
    data = DATA_START_US + np.arange(len(bits)) + np.where(bits == 1, 0.0, 0.5)
    return np.concatenate([np.array(PREAMBLE_US), data])


def burst_envelope(hexmsg: str, t0: float, fs: float) -> tuple[int, NDArray[np.float64]]:
    """(first sample index, envelope) with each sample = mean of the ideal envelope over it."""
    starts = t0 + _pulse_starts_us(hexmsg) * 1e-6
    ends = starts + PULSE_US * 1e-6
    k0 = int(np.floor(t0 * fs))
    k1 = int(np.ceil((t0 + BURST_US * 1e-6) * fs)) + 1
    edges = np.arange(k0, k1 + 1) / fs
    lo = np.maximum(edges[:-1, None], starts[None, :])
    hi = np.minimum(edges[1:, None], ends[None, :])
    overlap = np.clip(hi - lo, 0.0, None).sum(axis=1) * fs
    return k0, overlap


def generate(cfg: SynthConfig, chunk_samples: int = 1 << 20) -> tuple[list[Burst], Iterator[bytes]]:
    """The burst list, and a generator of the encoded sample bytes chunk by chunk."""
    seq = np.random.SeedSequence(cfg.seed)
    timing_seq, signal_seq = seq.spawn(2)
    bursts = schedule(cfg, np.random.default_rng(timing_seq))
    fs = cfg.sample_rate_hz
    n_total = int(round(cfg.seconds * fs))

    def chunks() -> Iterator[bytes]:
        rng = np.random.default_rng(signal_seq)
        phase0 = rng.uniform(0, 2 * np.pi)
        envs = [burst_envelope(b.hex, b.t, fs) for b in bursts]
        i = 0
        for c0 in range(0, n_total, chunk_samples):
            c1 = min(c0 + chunk_samples, n_total)
            env = np.zeros(c1 - c0)
            while i < len(envs) and envs[i][0] + len(envs[i][1]) <= c0:
                i += 1
            j = i
            while j < len(envs) and envs[j][0] < c1:
                k0, e = envs[j]
                a, b = max(k0, c0), min(k0 + len(e), c1)
                env[a - c0 : b - c0] += e[a - k0 : b - k0]
                j += 1
            k = np.arange(c0, c1)
            carrier = np.exp(1j * (phase0 + 2 * np.pi * cfg.carrier_offset_hz * k / fs))
            # interleaved draws, so the stream does not depend on the chunk size
            noise = rng.normal(0.0, cfg.noise_rms, 2 * (c1 - c0))
            z = cfg.amplitude * env * carrier + noise[0::2] + 1j * noise[1::2]
            data, _ = from_complex(z, cfg.fmt)
            yield data

    return bursts, chunks()


def truth_lines(bursts: Sequence[Burst]) -> str:
    return "".join(
        json.dumps({"t": b.t, "hex": b.hex} | (b.truth or {}), separators=(",", ":")) + "\n"
        for b in bursts
    )


def write_synth(cfg: SynthConfig, out_dir: Path, name: str | None = None) -> IqManifest:
    """Write samples, truth.jsonl and manifest.json into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    bursts, chunks = generate(cfg)
    with (out_dir / samples_file(cfg.fmt)).open("wb") as f:
        for data in chunks:
            f.write(data)
    (out_dir / "truth.jsonl").write_text(truth_lines(bursts), encoding="utf-8")
    return write_manifest(
        out_dir,
        name=name or out_dir.name,
        fmt=cfg.fmt,
        sample_rate_hz=cfg.sample_rate_hz,
        center_freq_hz=1090e6,
        synthetic=True,
        origin=IqOrigin(
            kind="synthetic",
            note="adsbt iq synth; truth.jsonl lists every burst"
            + (f"; moving fleet of {len(cfg.traffic)} made-up aircraft" if cfg.traffic else ""),
        ),
        synth=SynthInfo(
            seed=cfg.seed,
            bursts=len(bursts),
            frames=[] if cfg.traffic else sorted(set(check_frames(cfg.frames))),
            amplitude=cfg.amplitude,
            noise_rms=cfg.noise_rms,
            carrier_offset_hz=cfg.carrier_offset_hz,
        ),
    )
