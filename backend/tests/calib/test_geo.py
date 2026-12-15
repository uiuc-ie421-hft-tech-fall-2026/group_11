import numpy as np
import pytest

from adsb_trust.calib.geo import LocalFrame, to_ecef, to_geodetic


def test_ecef_known_points() -> None:
    assert to_ecef(0, 0, 0) == pytest.approx([6378137.0, 0, 0])
    assert to_ecef(90, 0, 0)[2] == pytest.approx(6356752.3142, abs=1e-3)  # WGS84 polar radius


@pytest.mark.parametrize("p", [(41.98, -87.9, 200.0), (-33.9, 151.2, 5.0), (0.0, 179.9, 11000.0)])
def test_geodetic_round_trip(p: tuple[float, float, float]) -> None:
    lat, lon, alt = to_geodetic(to_ecef(*p))
    assert (lat, lon) == pytest.approx(p[:2], abs=1e-10)
    assert alt == pytest.approx(p[2], abs=1e-4)


def test_local_frame_axes_and_distance() -> None:
    f = LocalFrame(41.98, -87.9, 200.0)
    assert f.enu(41.98, -87.9, 210.0) == pytest.approx([0, 0, 10], abs=1e-6)
    north = f.enu(41.99, -87.9, 200.0)
    assert north[1] == pytest.approx(1110.7, abs=1) and abs(north[0]) < 1e-6
    assert f.enu(41.98, -87.89, 200.0)[0] > 800
    back = f.geodetic(np.array([1200.0, -800.0, 30.0]))
    assert f.enu(*back) == pytest.approx([1200, -800, 30], abs=1e-3)
