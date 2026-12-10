import io
import time
from pathlib import Path

import pytest

from adsb_trust.iq.files import IqInput
from adsb_trust.iq.replay import ReplayStats, paced_chunks, replay_to


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s


def _src(tmp_path: Path, samples: int, rate: float = 1000.0) -> IqInput:
    p = tmp_path / "x.sc16"
    p.write_bytes(bytes(range(256)) * (samples * 4 // 256) + b"\x00" * (samples * 4 % 256))
    return IqInput(p, "sc16", rate)


def test_deadlines_follow_the_sample_clock(tmp_path: Path) -> None:
    clk = FakeClock()
    src = _src(tmp_path, 100)
    out = list(paced_chunks(src, chunk_ms=10, clock=clk, sleep=clk.sleep))
    assert b"".join(out) == src.path.read_bytes()
    assert len(out) == 10  # 10 samples per 10 ms chunk
    # chunk k is due k * 10 ms after start; no drift accumulates
    assert clk.now - 100.0 == pytest.approx(0.09)
    assert all(s == pytest.approx(0.01) for s in clk.sleeps)


def test_speed_and_late_chunks(tmp_path: Path) -> None:
    clk = FakeClock()
    list(paced_chunks(_src(tmp_path, 100), speed=4, chunk_ms=10, clock=clk, sleep=clk.sleep))
    assert clk.now - 100.0 == pytest.approx(0.09 / 4)
    # a clock that is already late never sleeps and records the lag
    st = ReplayStats()
    late = iter([0.0] + [10.0] * 20)
    list(paced_chunks(_src(tmp_path, 30), chunk_ms=10, clock=lambda: next(late), sleep=None,  # type: ignore[arg-type]
                      stats=st))  # fmt: skip
    assert st.max_lag_s == pytest.approx(10.0)


def test_unthrottled_loop_and_errors(tmp_path: Path) -> None:
    src = _src(tmp_path, 50)
    st = ReplayStats()
    out = list(paced_chunks(src, speed=0, loop=True, max_loops=3, stats=st, sleep=None))  # type: ignore[arg-type]
    assert st.loops == 3 and len(b"".join(out)) == 3 * 200 and st.samples == 150
    with pytest.raises(ValueError):
        list(paced_chunks(src, speed=-1))


def test_real_time_pace(tmp_path: Path) -> None:
    """A 1 s file takes about 1 s (IQ-01: within a few percent here, 1% over 60 s by hand)."""
    src = _src(tmp_path, 240_000, rate=240_000.0)
    sink = io.BytesIO()
    t0 = time.monotonic()
    st = replay_to(sink, src)
    elapsed = time.monotonic() - t0
    assert len(sink.getvalue()) == 960_000 and st.samples == 240_000
    assert 0.98 <= elapsed <= 1.10


class Hangup(io.BytesIO):
    def write(self, b) -> int:  # type: ignore[no-untyped-def, override]
        raise BrokenPipeError


def test_reader_going_away_stops_quietly(tmp_path: Path) -> None:
    st = replay_to(Hangup(), _src(tmp_path, 50), speed=0)
    assert st.bytes > 0
