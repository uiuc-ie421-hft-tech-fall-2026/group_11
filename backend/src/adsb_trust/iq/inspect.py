"""Summarise an IQ file: size, duration, signal level, clipping and DC offset.

Levels are in dBFS (decibels relative to the format's full scale, 0 dBFS = full scale), the
same scale readsb reports for message signal levels. A file whose peak sits at 0 dBFS with
many clipped values was recorded with too much gain; a mean level near the noise floor of the
format suggests the wrong format or scale was assumed.

Sources:
    readsb convert.c (format scaling, see formats.py); dBFS as 10*log10 of mean power
    relative to full scale, the same convention readsb/dump1090 use for signal level
    (dump1090-fa net_io.c, see CREDITS.md).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from adsb_trust.iq.files import IqInput
from adsb_trust.iq.formats import INFO, read_chunks


@dataclass(frozen=True)
class IqSummary:
    file: str
    format: str
    sample_rate_hz: float
    center_freq_hz: float | None
    samples: int
    duration_s: float
    mean_power_dbfs: float | None
    peak_power_dbfs: float | None
    clipped_fraction: float
    dc_offset_i: float
    dc_offset_q: float

    def as_dict(self) -> dict[str, object]:
        return {k: v for k, v in asdict(self).items() if v is not None}


def _db(power: float) -> float | None:
    return round(10 * math.log10(power), 2) if power > 0 else None


def summarize(src: IqInput, *, max_samples: int | None = None, chunk: int = 1 << 18) -> IqSummary:
    info = INFO[src.format]
    lo, hi = {
        "sc16q11": (-2048, 2047),
        "sc16": (-32768, 32767),
        "uc8": (0, 255),
        "cf32": (-1.0, 1.0),
    }[src.format]
    n = 0
    power_sum = 0.0
    peak = 0.0
    clipped = 0
    dc = 0j
    with src.path.open("rb") as f:
        for block in read_chunks(f, src.format, chunk):
            raw = np.frombuffer(block, dtype=info.dtype)
            if max_samples is not None and n + len(raw) // 2 > max_samples:
                raw = raw[: 2 * (max_samples - n)]
            z = (raw[0::2].astype(np.float64) - info.offset) / info.full_scale + 1j * (
                (raw[1::2].astype(np.float64) - info.offset) / info.full_scale
            )
            p = z.real**2 + z.imag**2
            n += len(z)
            power_sum += float(p.sum())
            peak = max(peak, float(p.max(initial=0.0)))
            clipped += int(np.count_nonzero((raw <= lo) | (raw >= hi)))
            dc += complex(z.sum())
            if max_samples is not None and n >= max_samples:
                break
    mean = power_sum / n if n else 0.0
    return IqSummary(
        file=src.path.name,
        format=src.format,
        sample_rate_hz=src.sample_rate_hz,
        center_freq_hz=src.center_freq_hz,
        samples=src.samples,
        duration_s=round(src.duration_s, 6),
        mean_power_dbfs=_db(mean),
        peak_power_dbfs=_db(peak),
        clipped_fraction=round(clipped / (2 * n), 6) if n else 0.0,
        dc_offset_i=round((dc / n).real, 6) if n else 0.0,
        dc_offset_q=round((dc / n).imag, 6) if n else 0.0,
    )
