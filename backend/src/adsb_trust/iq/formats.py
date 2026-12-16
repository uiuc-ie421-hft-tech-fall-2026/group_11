"""IQ sample formats: how one complex sample is stored as bytes, and conversion between them.

An IQ file is a flat stream of interleaved I and Q values with no header. The decoder needs
to be told the format. We use readsb's names and scaling so that what we write is exactly
what readsb reads:

    sc16q11  int16 I, int16 Q, little-endian, full scale 2048 (12-bit ADCs such as the
             Pluto's AD9363, LSB-aligned). readsb divides by 2048.
    sc16     int16 I, int16 Q, little-endian, full scale 32768. readsb divides by 32768.
    uc8      uint8 I, uint8 Q, centred on 127.5 (RTL-SDR style). readsb: (v - 127.5) / 127.5.
    cf32     float32 I, float32 Q, little-endian, full scale 1.0 (GNU Radio file sink).
             readsb cannot read this; convert it first.

Values are converted to complex64 with full scale 1.0 and back. Converting to an integer
format rounds to the nearest integer and clips to the format's range (clipped samples are
counted).

Sources:
    readsb (wiedehopf), https://github.com/wiedehopf/readsb , convert.c at commit 5a43f40
    (UC8: (v - 127.5) / 127.5; SC16: v / 32768; SC16Q11: v / 2048) and sdr_ifile.c
    (--iformat UC8, SC16, SC16Q11), read 2026-12-10;
    Analog Devices libiio, doc/source/theory.md (12-bit samples in 16-bit containers);
    GNU Radio File Sink, https://wiki.gnuradio.org/index.php/File_Sink (complex float32);
    SigMF specification, https://github.com/sigmf/SigMF/blob/main/sigmf-spec.md
    (datatype names ci16_le, cu8, cf32_le).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import IO, BinaryIO, Literal, get_args

import numpy as np
from numpy.typing import NDArray

IqFormat = Literal["sc16q11", "sc16", "uc8", "cf32"]
FORMATS: tuple[IqFormat, ...] = get_args(IqFormat)

#: Formats readsb (and dump1090-fa) accept with --iformat, by our name.
DECODER_FORMATS: dict[IqFormat, str] = {"sc16q11": "SC16Q11", "sc16": "SC16", "uc8": "UC8"}


@dataclass(frozen=True)
class FormatInfo:
    dtype: str  # numpy dtype of one I or Q value
    bytes_per_sample: int  # one complex sample (I and Q)
    full_scale: float
    offset: float


INFO: dict[IqFormat, FormatInfo] = {
    "sc16q11": FormatInfo("<i2", 4, 2048.0, 0.0),
    "sc16": FormatInfo("<i2", 4, 32768.0, 0.0),
    "uc8": FormatInfo("u1", 2, 127.5, 127.5),
    "cf32": FormatInfo("<f4", 8, 1.0, 0.0),
}

#: File extensions we recognise, and the SigMF datatype each format corresponds to.
EXTENSIONS: dict[str, IqFormat] = {
    ".sc16q11": "sc16q11",
    ".sc16": "sc16",
    ".cs16": "sc16",
    ".uc8": "uc8",
    ".cu8": "uc8",
    ".cf32": "cf32",
    ".cfile": "cf32",
}
SIGMF_DATATYPES: dict[str, IqFormat] = {"ci16_le": "sc16", "cu8": "uc8", "cf32_le": "cf32"}


def parse_format(name: str) -> IqFormat:
    key = name.strip().lower()
    for fmt in FORMATS:
        if key == fmt:
            return fmt
    raise ValueError(f"unknown IQ format {name!r}; expected one of {', '.join(FORMATS)}")


def bytes_per_sample(fmt: IqFormat) -> int:
    return INFO[fmt].bytes_per_sample


def to_complex(data: bytes, fmt: IqFormat) -> NDArray[np.complex64]:
    """Decode whole samples from ``data`` (a trailing partial sample is an error)."""
    info = INFO[fmt]
    if len(data) % info.bytes_per_sample:
        raise ValueError(f"{len(data)} bytes is not a whole number of {fmt} samples")
    raw = np.frombuffer(data, dtype=info.dtype).astype(np.float32)
    raw = (raw - np.float32(info.offset)) / np.float32(info.full_scale)
    return (raw[0::2] + 1j * raw[1::2]).astype(np.complex64)


def from_complex(z: NDArray[np.complexfloating], fmt: IqFormat) -> tuple[bytes, int]:
    """Encode samples; returns (bytes, number of I or Q values that had to be clipped)."""
    info = INFO[fmt]
    inter = np.empty(2 * len(z), dtype=np.float64)
    inter[0::2] = z.real
    inter[1::2] = z.imag
    scaled = inter * info.full_scale + info.offset
    if fmt == "cf32":
        return scaled.astype("<f4").tobytes(), 0
    lo, hi = (-32768, 32767) if info.dtype == "<i2" else (0, 255)
    if fmt == "sc16q11":
        lo, hi = -2048, 2047
    rounded = np.rint(scaled)
    clipped = int(np.count_nonzero((rounded < lo) | (rounded > hi)))
    return np.clip(rounded, lo, hi).astype(info.dtype).tobytes(), clipped


def read_chunks(f: IO[bytes], fmt: IqFormat, chunk_samples: int) -> Iterator[bytes]:
    """Yield whole-sample chunks of raw bytes; drops a trailing partial sample."""
    bps = bytes_per_sample(fmt)
    want = chunk_samples * bps
    carry = b""
    while True:
        block = f.read(want - len(carry))
        if not block:
            break
        data = carry + block
        whole = len(data) - len(data) % bps
        carry = data[whole:]
        if whole:
            yield data[:whole]


@dataclass
class ConvertStats:
    samples: int = 0
    clipped_values: int = 0


def convert_stream(
    src: BinaryIO,
    src_fmt: IqFormat,
    dst: BinaryIO,
    dst_fmt: IqFormat,
    *,
    gain: float = 1.0,
    chunk_samples: int = 1 << 18,
) -> ConvertStats:
    """Convert a sample stream between formats, chunk by chunk (never loads the whole file)."""
    stats = ConvertStats()
    for chunk in read_chunks(src, src_fmt, chunk_samples):
        z = to_complex(chunk, src_fmt)
        if gain != 1.0:
            z = (z * np.float32(gain)).astype(np.complex64)
        out, clipped = from_complex(z, dst_fmt)
        dst.write(out)
        stats.samples += len(z)
        stats.clipped_values += clipped
    return stats
