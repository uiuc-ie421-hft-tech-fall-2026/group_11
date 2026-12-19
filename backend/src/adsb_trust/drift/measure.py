"""How one antenna's copy of a message differs from the reference antenna's copy.

Both copies are the same transmission, so one is the other turned in phase, scaled and slightly
delayed, plus noise. With x the reference and y the other copy (complex samples):

    time       slope of the cross-spectrum's phase over frequency (a delay turns high
               frequencies more than low ones)
    phase      angle of sum(conj(x) * y), with y moved back by that time
    gain       size of that sum over the energy of x, in dB
    coherence  size of that sum over sqrt(energy of x * energy of y): 1 = identical shapes

Only aircraft whose last position message was sent from the ground are measured.

Streams on another receiver (another ``sync_group``, with ``[drift] align = "arrival_time"``) have
their own clock: each such receiver's first stream is decoded too, ``align.ClockTracker`` learns
where the reference's samples fall in its file, and the message is cut there, moved by the part of
a sample that is left over.

Sources:
    Coherence and delay from the cross-spectrum phase: G. C. Carter, "Coherence and time delay
    estimation", Proceedings of the IEEE 75(2), 1987; C. Knapp and G. C. Carter, "The generalized
    correlation method for estimation of time delay", IEEE Trans. ASSP 24(4), 1976.
    DF11 parity carries the interrogator code in its low 7 bits: ICAO Annex 10 Vol. IV; same rule
    in dump1090-fa mode_s.c, https://github.com/flightaware/dump1090.
    Type codes of surface (5-8) and airborne (9-18, 20-22) positions: J. Sun, "The 1090 Megahertz
    Riddle", 2nd ed., 2021, https://mode-s.org/decode/.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from adsb_trust.drift.align import AlignSettings, ClockFit, ClockTracker
from adsb_trust.drift.config import AddedDrift, DriftConfig
from adsb_trust.drift.decode import Decoder, Heard
from adsb_trust.drift.streams import RATE_HZ, StreamSet
from adsb_trust.iq.formats import bytes_per_sample, to_complex
from adsb_trust.iq.traffic import crc24

Samples = NDArray[np.complex64]
CHUNK = 240_000  # 0.1 s
HISTORY = 80  # chunks kept: 8 s, well over what the decoder holds back
MAX_LAG = 30 * CHUNK  # let the decoder catch up beyond this
COARSE = np.arange(-1000, 1001, 100) * 1e-9  # delays tried first, in seconds


@dataclass(frozen=True)
class Difference:
    phase_deg: float
    gain_db: float
    time_ns: float
    coherence: float


@dataclass(frozen=True)
class Message:
    """One message of an aircraft, with each other stream's difference from the reference."""

    t: float  # seconds since the first sample
    icao: str
    payload: bytes
    differences: dict[str, Difference] = field(default_factory=dict)
    level_db: float | None = None  # mean power on the reference stream, dB full scale


@dataclass
class MeasureStats:
    seconds: float = 0.0
    messages: int = 0  # everything the decoder reported
    measured: int = 0
    too_late: int = 0  # samples already dropped when the message arrived
    clocks: dict[str, ClockFit] = field(default_factory=dict)  # other receivers, by sync_group
    unaligned: int = 0  # messages another receiver could not be measured for (no clock yet)


def address_of(payload: bytes) -> str | None:
    """Address of an aircraft's own DF17 or DF11 message, or None if damaged or another type."""
    df = payload[0] >> 3
    if df not in (11, 17):
        return None
    syndrome = crc24(payload[:-3]) ^ int.from_bytes(payload[-3:], "big")
    if syndrome > (0x7F if df == 11 else 0):
        return None
    return payload[1:4].hex()


def type_code(payload: bytes) -> int | None:
    return payload[4] >> 3 if payload[0] >> 3 == 17 else None


def compare(x: Samples, y: Samples) -> Difference | None:
    """``y`` relative to ``x``; None if either is empty of signal."""
    ex, ey = float(np.vdot(x, x).real), float(np.vdot(y, y).real)
    if ex <= 0 or ey <= 0:
        return None
    cross = np.conj(np.fft.fft(x)) * np.fft.fft(y)
    turn = 2 * np.pi * np.fft.fftfreq(len(x), 1 / RATE_HZ)  # radians per second of delay
    # rough delay first (best of a grid), because the straight-line fit only holds for small angles
    delay = float(COARSE[np.argmax(np.abs(np.exp(1j * np.outer(COARSE, turn)) @ cross))])
    centre = 0.0
    for _ in range(3):
        c = cross * np.exp(1j * turn * delay)
        c *= np.exp(-1j * np.angle(c.sum()))
        weight = float(c.real.sum())
        if weight <= 0:
            return None
        centre = float((turn * c.real).sum()) / weight
        curve = float(((turn - centre) ** 2 * c.real).sum())
        if curve <= 0:
            return None
        delay -= float(((turn - centre) * c.imag).sum()) / curve
    # Lined up in time, so a delay is not mistaken for a weaker signal. The phase is the one at
    # the middle of the signal's spectrum, where an error in the delay does not affect it.
    z = complex((cross * np.exp(1j * (turn - centre) * delay)).sum()) / len(x)
    if z == 0:
        return None
    return Difference(
        math.degrees(math.atan2(z.imag, z.real)),
        20 * math.log10(abs(z) / ex),
        delay * 1e9,
        abs(z) / math.sqrt(ex * ey),
    )


def shift(y: Samples, samples: float) -> Samples:
    """``y`` moved earlier by part of a sample (frequency domain, so the shape is kept)."""
    turn = np.exp(2j * np.pi * np.fft.fftfreq(len(y)) * samples)
    out: Samples = np.fft.ifft(np.fft.fft(y) * turn).astype(np.complex64)
    return out


def align_settings(cfg: DriftConfig) -> AlignSettings:
    s = cfg.settings
    return AlignSettings(
        search_s=s.align_search_s,
        max_ppm=s.align_max_ppm,
        tolerance_us=s.align_tolerance_us,
        min_pairs=s.align_min_pairs,
        span_s=s.align_span_s,
    )


def add_drift(y: Samples, d: AddedDrift, t: float) -> Samples:
    """``y`` as it would look ``t`` seconds into the drift (phase is that of the carrier)."""
    minutes = t / 60
    spectrum = np.fft.fft(y) * np.exp(
        -2j * np.pi * np.fft.fftfreq(len(y), 1 / RATE_HZ) * d.time_ns_per_min * minutes * 1e-9
    )
    change = 10 ** (d.gain_db_per_min * minutes / 20) * np.exp(
        1j * math.radians(d.phase_deg_per_min * minutes)
    )
    out: Samples = (np.fft.ifft(spectrum) * change).astype(np.complex64)
    return out


class _Recent:
    """The last few seconds of every stream, by sample number."""

    def __init__(self, formats: list[str]) -> None:
        self.sizes = [bytes_per_sample(f) for f in formats]  # type: ignore[arg-type]
        self.formats = formats
        self.blocks: deque[list[bytes]] = deque()
        self.first = 0  # chunk number of blocks[0]
        self.end = 0  # samples received

    def add(self, chunk: list[bytes]) -> None:
        self.blocks.append(chunk)
        self.end += len(chunk[0]) // self.sizes[0]
        if len(self.blocks) > HISTORY:
            self.blocks.popleft()
            self.first += 1

    def cut(self, stream: int, start: int, n: int) -> Samples | None:
        k, offset = divmod(start, CHUNK)
        k -= self.first
        if k < 0 or start + n > self.end:
            return None
        size = self.sizes[stream]
        raw = self.blocks[k][stream][offset * size : (offset + n) * size]
        if offset + n > CHUNK:
            raw += self.blocks[k + 1][stream][: (offset + n - CHUNK) * size]
        return to_complex(raw, self.formats[stream])  # type: ignore[arg-type]


def messages(
    cfg: DriftConfig,
    stats: MeasureStats | None = None,
    speed: float | None = None,
    everything: bool = False,
) -> Iterator[Message]:
    """Every intact message of aircraft on the ground, in order, measured on every stream.

    Also yields an aircraft's first airborne position after it was on the ground (not measured),
    so that a take-off ends its stop. With ``everything``, every intact DF11 and DF17 message is
    measured, airborne or not (for the antenna geometry, Phase 16).
    """
    st = stats if stats is not None else MeasureStats()
    names = [s.name for s in cfg.streams]
    ref = names.index(cfg.reference)
    home = cfg.streams[ref].sync_group
    # each other receiver: the stream that is decoded for it, and its clock
    leader: dict[str, int] = {}
    for i, s in enumerate(cfg.streams):
        if s.sync_group != home:
            leader.setdefault(s.sync_group, i)
    clocks = {g: ClockTracker(align_settings(cfg)) for g in leader}
    others: dict[int, Decoder] = {}
    grounded: set[str] = set()
    with StreamSet(cfg.streams, speed) as streams:
        recent = _Recent(list(streams.formats))
        decoder: Decoder | None = None
        waiting: deque[Heard] = deque()
        quiet_since = -1.0

        def ready(final: bool) -> Iterator[Message]:
            while waiting:
                h = waiting[0]
                n = int((8 + 8 * len(h.payload)) * 1e-6 * RATE_HZ)
                start = round(h.sample)
                there = {
                    g: c.fit.map(start) for g, c in clocks.items() if c.ready and c.fit is not None
                }
                last = max([start, *(round(v) + 1 for v in there.values())])
                if last + n > recent.end and not final:
                    return  # its last samples have not been read yet
                waiting.popleft()
                st.messages += 1
                icao = address_of(h.payload)
                if icao is None or start < 0:
                    continue
                t = h.sample / RATE_HZ
                tc = type_code(h.payload)
                if not everything:
                    if tc is not None and (9 <= tc <= 18 or 20 <= tc <= 22):
                        if icao in grounded:
                            grounded.remove(icao)
                            yield Message(t, icao, h.payload)
                        continue
                    if tc is not None and 5 <= tc <= 8:
                        grounded.add(icao)
                    if icao not in grounded:
                        continue
                x = recent.cut(ref, start, n)
                if x is None:
                    st.too_late += 1
                    yield Message(t, icao, h.payload)
                    continue
                found = {}
                missed = False
                for i, s in enumerate(cfg.streams):
                    if i == ref:
                        continue
                    if s.sync_group == home:
                        y = recent.cut(i, start, n)
                    elif s.sync_group in there:
                        at = there[s.sync_group]
                        whole = int(np.floor(at))
                        y = recent.cut(i, whole, n + 1)
                        y = None if y is None else shift(y, at - whole)[:n]
                    else:
                        y, missed = None, True
                    if y is None:
                        continue
                    if s.test_drift is not None:
                        y = add_drift(y, s.test_drift, t)
                    d = compare(x, y)
                    if d is not None:
                        found[s.name] = d
                st.measured += 1
                st.unaligned += missed
                power = float(np.vdot(x, x).real) / len(x)
                level = 10 * math.log10(power) if power > 0 else None
                yield Message(t, icao, h.payload, found, level)

        try:
            for chunk in streams.chunks(CHUNK):
                recent.add(chunk)
                if decoder is None:
                    decoder = Decoder(
                        cfg.decoder.binary, streams.formats[ref], cfg.decoder.delay_us
                    )
                    for i in leader.values():
                        others[i] = Decoder(
                            cfg.decoder.binary, streams.formats[i], cfg.decoder.delay_us
                        )
                decoder.feed(chunk[ref])
                for i, d in others.items():
                    d.feed(chunk[i])
                st.seconds = recent.end / RATE_HZ
                give_up = time.monotonic() + 1.0
                decoders = [decoder, *others.values()]
                while (
                    recent.end - (slowest := min(d.last_sample for d in decoders)) > MAX_LAG
                    and slowest != quiet_since
                ):
                    if time.monotonic() > give_up:  # nothing on the air: do not wait again
                        quiet_since = slowest
                        break
                    time.sleep(0.002)
                heard = decoder.heard()
                for g, i in leader.items():
                    clocks[g].add(heard, others[i].heard())
                waiting.extend(heard)
                yield from ready(False)
            if decoder is not None:
                decoder.finish()
                for d in others.values():
                    d.finish()
                heard = decoder.heard()
                for g, i in leader.items():
                    clocks[g].add(heard, others[i].heard())
                waiting.extend(heard)
                yield from ready(True)
        finally:
            for g, c in clocks.items():
                if c.fit is not None:
                    st.clocks[g] = c.fit
            if decoder is not None:
                decoder.kill()
            for d in others.values():
                d.kill()
