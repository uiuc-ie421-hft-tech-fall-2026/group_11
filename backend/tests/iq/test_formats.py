import io

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from adsb_trust.iq.formats import (
    FORMATS,
    INFO,
    bytes_per_sample,
    convert_stream,
    from_complex,
    parse_format,
    read_chunks,
    to_complex,
)


def test_scaling_matches_readsb() -> None:
    # readsb convert.c: SC16Q11 / 2048, SC16 / 32768, UC8 (v - 127.5) / 127.5
    z = to_complex(np.array([2048, -1024], "<i2").tobytes(), "sc16q11")
    assert z[0] == pytest.approx(1.0 - 0.5j)
    z = to_complex(np.array([16384, 0], "<i2").tobytes(), "sc16")
    assert z[0] == pytest.approx(0.5)
    z = to_complex(bytes([255, 0]), "uc8")
    assert z[0] == pytest.approx(1.0 - 1.0j)
    assert [bytes_per_sample(f) for f in FORMATS] == [4, 4, 2, 8]


@pytest.mark.parametrize("fmt", FORMATS)
@given(st.lists(st.complex_numbers(max_magnitude=0.7), min_size=1, max_size=50))
def test_round_trip_within_one_step(fmt, values) -> None:  # type: ignore[no-untyped-def]
    z = np.array(values, dtype=np.complex128)
    data, clipped = from_complex(z, fmt)
    assert clipped == 0
    back = to_complex(data, fmt)
    step = 1.0 / INFO[fmt].full_scale
    assert np.allclose(back, z, atol=step if fmt != "cf32" else 1e-6)


def test_clipping_is_counted() -> None:
    data, clipped = from_complex(np.array([2.0 - 2.0j, 0.1j]), "sc16q11")
    assert clipped == 2
    assert np.frombuffer(data, "<i2").tolist()[:2] == [2047, -2048]
    _, clipped = from_complex(np.array([1.5 + 0j]), "uc8")
    assert clipped == 1
    _, clipped = from_complex(np.array([1.5 + 0j]), "sc16")
    assert clipped == 1


def test_partial_sample_rejected_and_format_names() -> None:
    with pytest.raises(ValueError):
        to_complex(b"\x00\x01\x02", "sc16q11")
    assert parse_format(" SC16Q11 ") == "sc16q11"
    with pytest.raises(ValueError):
        parse_format("float")


class Trickle(io.RawIOBase):
    """Returns at most 3 bytes per read, to split samples across reads."""

    def __init__(self, data: bytes) -> None:
        self.buf = io.BytesIO(data)

    def read(self, n: int = -1) -> bytes:
        return self.buf.read(min(n, 3) if n > 0 else 3)


def test_read_chunks_keeps_whole_samples() -> None:
    data = bytes(range(40)) + b"\x99"  # 10 sc16 samples plus a stray byte
    chunks = list(read_chunks(Trickle(data), "sc16", 4))  # type: ignore[arg-type]
    assert all(len(c) % 4 == 0 for c in chunks)
    assert b"".join(chunks) == data[:40]


def test_convert_stream_with_gain() -> None:
    src = np.array([1000, -1000, 0, 500], "<i2").tobytes()
    out = io.BytesIO()
    st_ = convert_stream(io.BytesIO(src), "sc16q11", out, "cf32", gain=2.0)
    assert st_.samples == 2 and st_.clipped_values == 0
    z = to_complex(out.getvalue(), "cf32")
    assert z[0] == pytest.approx(complex(2000 / 2048, -2000 / 2048))
