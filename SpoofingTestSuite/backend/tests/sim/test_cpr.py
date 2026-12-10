from hypothesis import given
from hypothesis import strategies as st

from spoof_suite.geo import haversine_m
from spoof_suite.sim.cpr import encode, quantize


def test_book_example() -> None:
    # The 1090 Megahertz Riddle, airborne position example (S7):
    # even frame lat_cpr 93000, lon_cpr 51372; odd frame 74158, 50194.
    assert encode(52.2572021484375, 3.91937255859375, 0) == (93000, 51372)
    assert encode(52.26578017412606, 3.938912527901786, 1) == (74158, 50194)


@given(st.floats(-80, 80), st.floats(-179.9, 179.9), st.integers(0, 1))
def test_quantize_close_and_on_grid(lat: float, lon: float, fmt: int) -> None:
    qlat, qlon = quantize(lat, lon, fmt)
    assert haversine_m(lat, lon, qlat, qlon) < 12.0
    assert quantize(qlat, qlon, fmt) == (qlat, qlon)
