import math

from hypothesis import given, settings
from hypothesis import strategies as st

from spoof_suite.geo import haversine_m
from spoof_suite.sim.trajectory import Leg, Trajectory, turn_legs


def _t(legs: list[Leg], gs: float = 250.0) -> Trajectory:
    return Trajectory(
        t0=0.0, lat=41.0, lon=-88.0, alt_ft=10000, gs_kt=gs, track_deg=90.0, legs=legs
    )


def test_straight_distance() -> None:
    tr = _t([Leg(60.0)])
    s = tr.state_at(60.0)
    assert abs(haversine_m(41.0, -88.0, s.lat, s.lon) - 250 * 1852 / 60) < 1.0


def test_turn_and_climb() -> None:
    tr = _t([turn_legs(90.0), Leg(60.0, vrate_fpm=2000.0)])
    assert abs(tr.state_at(30.0).track_deg - 180.0) < 0.01
    assert abs(tr.state_at(30.0).gs_kt - 250.0) < 1e-9
    assert abs(tr.state_at(90.0).alt_ft - 12000.0) < 1e-6
    assert tr.state_at(-5).t == 0.0 and tr.state_at(1e6).t == tr.t_end


def test_ground_floor_and_min_speed() -> None:
    tr = _t([Leg(120.0, vrate_fpm=-10000.0, accel_kt_s=-10.0)], gs=100.0)
    s = tr.state_at(120.0)
    assert s.alt_ft == 0.0 and s.vrate_fpm == 0.0 and s.gs_kt == 60.0


@settings(max_examples=30)
@given(st.floats(0.5, 299.5), st.floats(-5, 5))
def test_continuity(t: float, rate: float) -> None:
    tr = _t([Leg(100.0, turn_rate_deg_s=rate), Leg(100.0, vrate_fpm=1000), Leg(100.0)])
    a, b = tr.state_at(t), tr.state_at(t + 0.01)
    assert haversine_m(a.lat, a.lon, b.lat, b.lon) < 2.0
    assert abs(a.alt_ft - b.alt_ft) < 1.0
    assert min(abs(a.track_deg - b.track_deg), 360 - abs(a.track_deg - b.track_deg)) < 0.2
    assert not math.isnan(a.lat)
