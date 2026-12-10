import math

from hypothesis import given
from hypothesis import strategies as st

from spoof_suite import geo


def test_zero_and_one_degree() -> None:
    assert geo.haversine_m(41.0, -88.0, 41.0, -88.0) == 0.0
    d = geo.haversine_m(41.0, -88.0, 42.0, -88.0)
    assert abs(d - 111_195) / 111_195 < 1e-3


@given(
    lat=st.floats(-70, 70),
    lon=st.floats(-179, 179),
    brg=st.floats(0, 359.99),
    d=st.floats(1, 500_000),
)
def test_destination_roundtrip(lat: float, lon: float, brg: float, d: float) -> None:
    lat2, lon2 = geo.destination(lat, lon, brg, d)
    assert abs(geo.haversine_m(lat, lon, lat2, lon2) - d) < 1e-3
    b = geo.bearing_deg(lat, lon, lat2, lon2)
    assert 0 <= b < 360
    assert min(abs(b - brg), 360 - abs(b - brg)) < 1e-4 or d < 1


def test_enu_roundtrip_and_scale() -> None:
    e, n = geo.enu_offset(41.0, -88.0, 41.01, -87.99)
    lat, lon = geo.enu_to_latlon(41.0, -88.0, e, n)
    assert math.isclose(lat, 41.01, abs_tol=1e-9) and math.isclose(lon, -87.99, abs_tol=1e-9)
    assert math.isclose(math.hypot(e, n), geo.haversine_m(41.0, -88.0, 41.01, -87.99), rel_tol=1e-3)


def test_dateline_wrap() -> None:
    _, lon = geo.destination(0.0, 179.9, 90.0, 50_000)
    assert -180 <= lon < -179
