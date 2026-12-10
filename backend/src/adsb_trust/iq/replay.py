"""Play an IQ file back at its real sample rate (or a multiple of it), like a live radio.

A radio delivers samples at a fixed rate: 2.4 million per second for readsb. A replayed file
must do the same, or the decoder would chew through 13 minutes of samples in a few seconds and
the globe would show everything at once. The pacer sends the file in small chunks and, before
each chunk, waits until the wall clock says that many samples should have arrived:

    deadline(n) = start + n / (sample_rate * speed)

Waiting against the start time (not chunk to chunk) means rounding and scheduling delays never
accumulate into drift. ``speed=0`` sends as fast as the reader accepts. This is the one place
in the project that uses the wall clock on purpose; the bytes sent never depend on it.

Sources:
    readsb sdr_ifile.c (--throttle: "process samples at the original capture speed" uses the
    same idea inside readsb); see .planning/research/PIPELINE.md sections 3-4.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

from adsb_trust.iq.files import IqInput
from adsb_trust.iq.formats import bytes_per_sample, read_chunks

Clock = Callable[[], float]
Sleep = Callable[[float], None]


@dataclass
class ReplayStats:
    samples: int = 0
    bytes: int = 0
    loops: int = 0
    max_lag_s: float = 0.0  # worst time a chunk went out after its deadline


def chunk_samples_for(rate: float, chunk_ms: float) -> int:
    return max(1, int(rate * chunk_ms / 1000.0))


def timed_chunks(
    src: IqInput,
    *,
    speed: float = 1.0,
    chunk_ms: float = 10.0,
    loop: bool = False,
    max_loops: int | None = None,
    stats: ReplayStats | None = None,
) -> Iterator[tuple[float | None, bytes]]:
    """Yield (due time in seconds after the start, chunk); due is None when speed is 0.

    No waiting happens here, so the same schedule drives the blocking replayer and the
    asyncio TCP server.
    """
    if speed < 0:
        raise ValueError("speed must be >= 0 (0 means as fast as possible)")
    st = stats if stats is not None else ReplayStats()
    bps = bytes_per_sample(src.format)
    n = chunk_samples_for(src.sample_rate_hz, chunk_ms)
    sent = 0
    while True:
        with src.path.open("rb") as f:
            for chunk in read_chunks(f, src.format, n):
                due = sent / (src.sample_rate_hz * speed) if speed > 0 else None
                sent += len(chunk) // bps
                st.samples = sent
                st.bytes += len(chunk)
                yield due, chunk
        st.loops += 1
        if not loop or (max_loops is not None and st.loops >= max_loops):
            return


def paced_chunks(
    src: IqInput,
    *,
    speed: float = 1.0,
    chunk_ms: float = 10.0,
    loop: bool = False,
    max_loops: int | None = None,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
    stats: ReplayStats | None = None,
) -> Iterator[bytes]:
    """Yield the file's bytes in whole-sample chunks, each released at its due time."""
    st = stats if stats is not None else ReplayStats()
    start = clock()
    for due, chunk in timed_chunks(
        src, speed=speed, chunk_ms=chunk_ms, loop=loop, max_loops=max_loops, stats=st
    ):
        if due is not None:
            wait = start + due - clock()
            if wait > 0:
                sleep(wait)
            else:
                st.max_lag_s = max(st.max_lag_s, -wait)
        yield chunk


def replay_to(
    sink: BinaryIO,
    src: IqInput,
    *,
    speed: float = 1.0,
    chunk_ms: float = 10.0,
    loop: bool = False,
    max_loops: int | None = None,
    clock: Clock = time.monotonic,
    sleep: Sleep = time.sleep,
) -> ReplayStats:
    """Write a paced replay into ``sink`` (stdout, a FIFO or a file).

    Stops quietly if the reader goes away (for example readsb exits), like a radio whose
    listener hung up.
    """
    stats = ReplayStats()
    try:
        for chunk in paced_chunks(
            src,
            speed=speed,
            chunk_ms=chunk_ms,
            loop=loop,
            max_loops=max_loops,
            clock=clock,
            sleep=sleep,
            stats=stats,
        ):
            sink.write(chunk)
            sink.flush()
    except BrokenPipeError:
        pass
    return stats
