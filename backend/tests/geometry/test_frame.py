import math

import pytest

from adsb_trust.geometry.frame import (
    A_M,
    WAVELENGTH_M,
    dot,
    ecef,
    enu,
    phase_deg,
    unit,
    wrap_deg,
)

SITE = (41.9786, -87.9048, 204.8)


def test_ecef_on_the_equator_and_pole() -> None:
    assert ecef(0.0, 0.0, 0.0) == pytest.approx((A_M, 0.0, 0.0))
    assert ecef(90.0, 0.0, 0.0)[2] == pytest.approx(6_356_752.314, abs=1e-3)  # polar radius


def test_enu_axes() -> None:
    assert enu(SITE, SITE[0], SITE[1], SITE[2] + 1000) == pytest.approx((0, 0, 1000), abs=1e-6)
    e, n, u = enu(SITE, SITE[0] + 0.01, SITE[1], SITE[2])
    assert e == pytest.approx(0, abs=1e-6) and n == pytest.approx(1112, abs=2) and u < 0
    e, n, _ = enu(SITE, SITE[0], SITE[1] + 0.01, SITE[2])
    assert e == pytest.approx(828, abs=2) and abs(n) < 0.1


def test_phase_from_a_baseline() -> None:
    assert WAVELENGTH_M == pytest.approx(0.2750, abs=1e-4)
    east = (1.0, 0.0, 0.0)
    quarter = (WAVELENGTH_M / 4, 0.0, 0.0)  # second antenna a quarter wave towards the aircraft
    assert phase_deg(quarter, east) == pytest.approx(90.0)
    assert phase_deg(quarter, (-1.0, 0.0, 0.0)) == pytest.approx(-90.0)
    assert phase_deg(quarter, (0.0, 1.0, 0.0), offset_deg=30.0) == pytest.approx(30.0)
    assert phase_deg((3 * WAVELENGTH_M, 0, 0), east) == pytest.approx(0.0, abs=1e-9)


def test_small_helpers() -> None:
    assert unit((3.0, 0.0, 4.0)) == pytest.approx((0.6, 0.0, 0.8))
    assert dot((1, 2, 3), (4, 5, 6)) == 32
    assert wrap_deg(190.0) == pytest.approx(-170.0) and wrap_deg(-180.0) == -180.0
    assert wrap_deg(math.degrees(2 * math.pi)) == pytest.approx(0.0)
