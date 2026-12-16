"""Read several IQ streams in step: chunk k of every stream covers the same samples.

Each source runs as its own ``adsbt iq source FILE`` process, the same command that feeds the
decoder pipeline, so a recorded file, a TCP stream and a radio all look the same here. Streams
that name the same source with different ``channel`` numbers share one process, and its
interleaved samples are separated.

Sources: none needed (our own plumbing). Interleaved channel order: Analog Devices libiio,
    https://github.com/analogdevicesinc/libiio (samples of all enabled channels, one after another).
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import TracebackType

import numpy as np

from adsb_trust.drift.config import DriftConfigError, StreamConfig
from adsb_trust.iq.files import resolve
from adsb_trust.iq.formats import DECODER_FORMATS, IqFormat, bytes_per_sample
from adsb_trust.iq.source import FileSource, PlutoSource, load_source

RATE_HZ = 2.4e6  # what readsb needs


class _Source:
    def __init__(self, path: Path) -> None:
        src = load_source(path)
        self.channels = 1
        if isinstance(src, FileSource):
            inp = resolve(src.path, fmt=src.format, rate=src.rate, member=src.member)
            self.format: IqFormat = inp.format
            rate = inp.sample_rate_hz
        else:
            self.format, self.channels = src.format, src.channels
            rate = src.sample_rate_hz if isinstance(src, PlutoSource) else src.rate
        if abs(rate - RATE_HZ) > 1 or self.format not in DECODER_FORMATS:
            raise DriftConfigError(
                f"{path.name}: {self.format} at {rate:g} S/s; need 2.4 MS/s in a decoder format "
                f"({', '.join(DECODER_FORMATS)})"
            )
        self.path = path
        self.proc: subprocess.Popen[bytes] | None = None

    def start(self, speed: float | None) -> None:
        argv = [sys.executable, "-m", "adsb_trust", "iq", "source", str(self.path)]
        if speed is not None:
            argv += ["--speed", str(speed)]
        self.proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def read(self, samples: int) -> bytes:
        """Up to ``samples`` samples of every channel; fewer only at the end."""
        assert self.proc is not None and self.proc.stdout is not None
        return self.proc.stdout.read(samples * self.channels * bytes_per_sample(self.format))

    def stop(self) -> None:
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait()
            if self.proc.stdout is not None:
                self.proc.stdout.close()


class StreamSet:
    """``with StreamSet(streams) as s: for chunks in s.chunks(n)``: one byte string per stream."""

    def __init__(self, streams: Sequence[StreamConfig], speed: float | None = None) -> None:
        self.streams = streams
        self.speed = speed  # for files, in place of the one in their source file
        self.sources: dict[Path, _Source] = {}
        for s in streams:
            src = self.sources.setdefault(s.source.resolve(), _Source(s.source))
            if s.channel >= src.channels:
                raise DriftConfigError(
                    f"stream {s.name}: {s.source.name} has {src.channels} channel(s)"
                )
        used = [(s.source.resolve(), s.channel) for s in streams]
        if len(set(used)) != len(used):
            raise DriftConfigError("two streams read the same source and channel")
        self.formats = [self.sources[s.source.resolve()].format for s in streams]
        for path in self.sources:
            if len({s.offset_samples for s in streams if s.source.resolve() == path}) > 1:
                raise DriftConfigError("channels of one source must share offset_samples")

    def __enter__(self) -> StreamSet:
        for src in self.sources.values():
            src.start(self.speed)
        return self

    def __exit__(
        self, kind: type[BaseException] | None, e: BaseException | None, tb: TracebackType | None
    ) -> None:
        for src in self.sources.values():
            src.stop()

    def chunks(self, samples: int) -> Iterator[list[bytes]]:
        """Stops at the first stream that ends; what is left of the others is not used."""
        for s in {s.source.resolve(): s for s in self.streams}.values():
            src, left = self.sources[s.source.resolve()], s.offset_samples
            while left:
                got = len(src.read(min(left, samples)))
                if not got:
                    break
                left -= got // (src.channels * bytes_per_sample(src.format))
        while True:
            blocks = {p: src.read(samples) for p, src in self.sources.items()}
            out = [self._channel(blocks[s.source.resolve()], s) for s in self.streams]
            whole = min(
                len(b) // bytes_per_sample(f) for b, f in zip(out, self.formats, strict=True)
            )
            if whole:
                yield [
                    b[: whole * bytes_per_sample(f)] for b, f in zip(out, self.formats, strict=True)
                ]
            if whole < samples:
                return

    def _channel(self, block: bytes, s: StreamConfig) -> bytes:
        src = self.sources[s.source.resolve()]
        if src.channels == 1:
            return block
        size = bytes_per_sample(src.format)
        n = len(block) // (size * src.channels)
        raw = np.frombuffer(block, np.uint8, n * size * src.channels)
        return raw.reshape(n, src.channels, size)[:, s.channel].tobytes()
