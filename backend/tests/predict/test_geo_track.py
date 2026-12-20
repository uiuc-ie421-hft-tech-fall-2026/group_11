"""The local frame and track lookups (Phase 15)."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from adsb_trust.predict.geo import radii, to_geo, to_local
from adsb_trust.predict.track import (
    Fix,
    Segment,
    Target,
    Vel,
    acceleration,
    level_ft,
    pressure_alt_ft,
    split,
    turn_rate,
)

from .helpers import T0, fly


def test_degree_of_latitude_matches_the_standard_series() -> None:
    # metres per degree of latitude: 111132.954 - 559.822 cos 2φ + 1.175 cos 4φ
    for lat in (0.0, 30.0, 41.98, 60.0):
        series = (
            111_132.954
            - 559.822 * math.cos(math.radians(2 * lat))
            + 1.175 * math.cos(math.radians(4 * lat))
        )
        assert math.radians(1) * radii(lat)[0] == pytest.approx(series, abs=0.05)


@given(
    lat0=st.floats(-70, 70),
    lon0=st.floats(-180, 180),
    east=st.floats(-50_000, 50_000),
    north=st.floats(-50_000, 50_000),
)
def test_round_trip(lat0: float, lon0: float, east: float, north: float) -> None:
    lat, lon = to_geo(lat0, lon0, east, north)
    e, n = to_local(lat0, lon0, lat, lon)
    assert e == pytest.approx(east, abs=1e-4)
    assert n == pytest.approx(north, abs=1e-4)


def test_across_the_antimeridian() -> None:
    lat, lon = to_geo(10.0, 179.99, 5_000.0, 0.0)
    assert -180 <= lon < -179.9
    assert to_local(10.0, 179.99, lat, lon)[0] == pytest.approx(5_000.0, abs=1e-6)


def test_a_constant_track_is_straight_in_one_frame() -> None:
    fixes, _ = fly(seconds=120, speed_kt=480, track_deg=37)
    end = fixes[-1]
    east, north = to_local(fixes[0].lat, fixes[0].lon, end.lat, end.lon)
    dist = 480 * 1852 / 3600 * 120
    assert east == pytest.approx(dist * math.sin(math.radians(37)), abs=0.5)
    assert north == pytest.approx(dist * math.cos(math.radians(37)), abs=0.5)


def test_lookups_only_look_back() -> None:
    seg = Segment(
        "de0001",
        [Fix(T0, 41.0, -87.0), Fix(T0 + 1, 41.001, -87.0, 1000.0), Fix(T0 + 30, 41.01, -87.0)],
        [Vel(T0 + 0.5, 200.0, 90.0), Vel(T0 + 0.8, None, None, 64.0), Vel(T0 + 5, 210.0, 91.0)],
    )
    assert seg.fix_index(T0 - 1) == -1
    assert seg.last_fix(T0 + 1, 5) == seg.fixes[1]
    assert seg.last_fix(T0 + 7, 5) is None  # too old
    assert seg.last_vel(T0 + 1, 10) == seg.vels[0]  # skips the one without speed
    assert seg.last_vel(T0 + 0.4, 10) is None
    assert seg.last_vel(T0 + 20, 10) is None
    assert seg.recent_vels(T0 + 5, 10) == [seg.vels[0], seg.vels[2]]


def test_truth_interpolates_within_a_gap_limit() -> None:
    seg = Segment("de0001", [Fix(T0, 41.0, -87.0, 1000.0), Fix(T0 + 2, 41.002, -87.0, 1200.0),
                             Fix(T0 + 30, 41.01, -87.0)])  # fmt: skip
    mid = seg.truth(T0 + 1, 10)
    assert mid is not None
    assert (mid.lat, mid.alt_ft) == (pytest.approx(41.001), pytest.approx(1100.0))
    assert seg.truth(T0, 10) == seg.fixes[0]
    assert seg.truth(T0 + 10, 10) is None  # 28 s between the positions around it
    assert seg.truth(T0 - 1, 10) is None
    assert seg.truth(T0 + 31, 10) is None
    no_alt = Segment("de0001", [Fix(T0, 41.0, -87.0, 1000.0), Fix(T0 + 2, 41.0, -87.0)])
    truth = no_alt.truth(T0 + 1, 10)
    assert truth is not None and truth.alt_ft is None


def test_truth_across_the_antimeridian() -> None:
    seg = Segment("de0001", [Fix(T0, 10.0, 179.999), Fix(T0 + 2, 10.0, -179.999)])
    truth = seg.truth(T0 + 1, 10)
    assert truth is not None and abs(abs(truth.lon) - 180.0) < 1e-9


def test_turn_rate_unwraps_north() -> None:
    vels = [Vel(T0 + i, 200.0, (350.0 + 3.0 * i) % 360.0) for i in range(10)]
    assert turn_rate(vels) == pytest.approx(3.0)
    assert turn_rate(vels[:2]) is None
    assert turn_rate([Vel(T0 + i * 0.5, 200.0, 0.0) for i in range(5)]) is None  # 2 s span


def test_split_at_gaps_and_jumps() -> None:
    fixes, vels = fly(seconds=60)
    later, later_vels = fly(seconds=60, start=(41.98, -87.9))
    shifted = [Fix(f.t + 100, f.lat, f.lon) for f in later]  # back at the start, 111 km away
    jump = [Fix(f.t + 60.5, f.lat + 1.0, f.lon) for f in later[:10]]  # 111 km in 0.5 s
    lone = [Fix(T0 + 500, 41.0, -87.0)]
    tgts = [Target(T0 + 1, 5000.0), Target(T0 + 61, 6000.0), Target(T0 + 120, 7000.0)]
    segs = split("de0001", fixes + shifted + jump + lone, vels, tgts)
    assert [len(s.fixes) for s in segs] == [121, 10, 121]
    assert len(segs[0].vels) == 120 and segs[1].vels == []
    assert segs[0].targets == tgts[:1] and segs[1].targets == tgts[1:2]
    assert segs[2].targets == tgts[2:]
    assert all(s.icao == "de0001" for s in segs)
    assert len(split("de0001", fixes, vels, max_gap_s=0.1)) == 0  # every position alone


def test_level_in_pressure_altitude() -> None:
    assert pressure_alt_ft(1013.25) == 0.0
    # about 27-30 ft per hPa near sea level
    assert pressure_alt_ft(1020.0) == pytest.approx(-184, abs=1)
    assert pressure_alt_ft(1000.0) == pytest.approx(364, abs=1)
    assert level_ft(6016, 1020.0) == pytest.approx(6000 - 184, abs=1)  # 32 ft steps rounded
    assert level_ft(11008, None) == 11_000
    assert level_ft(36000, 0.0) == 36_000


def test_acceleration() -> None:
    vels = [Vel(T0 + i, 200.0 + 0.5 * i, 90.0) for i in range(10)]
    assert acceleration(vels) == pytest.approx(0.5)
    assert acceleration(vels[:2]) is None
