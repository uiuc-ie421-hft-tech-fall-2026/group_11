"""The predictors (Phase 15): exact on the motion they assume, and never peeking."""

from __future__ import annotations

import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from adsb_trust.predict.geo import to_local
from adsb_trust.predict.methods import (
    METHODS,
    DeadReckoning,
    Intent,
    Kalman,
    LastPosition,
    Limits,
    Prediction,
    TurnDecay,
    TurnRate,
)
from adsb_trust.predict.track import Fix, Segment, Target, Vel

from .helpers import T0, segment, targets

HORIZONS = (10.0, 30.0, 60.0, 120.0)


def errors(seg: Segment, method: object, anchor: float) -> list[float]:
    """Horizontal error in metres at each horizon, against the synthetic truth."""
    grid = method.predict(seg, [anchor], HORIZONS)  # type: ignore[attr-defined]
    out = []
    for h, p in zip(HORIZONS, grid[0], strict=True):
        truth = seg.truth(anchor + h, 10)
        assert p is not None and truth is not None
        out.append(math.hypot(*to_local(truth.lat, truth.lon, p.lat, p.lon)))
    return out


def test_straight_flight() -> None:
    seg = segment(seconds=300, track_deg=63, vrate_fpm=1500)
    a = T0 + 100.1  # between messages
    for method in (DeadReckoning(), TurnRate(), Kalman()):
        assert max(errors(seg, method, a)) < 2.0, method.name
    assert errors(seg, LastPosition(), a)[0] == pytest.approx(250 * 1852 / 3600 * 10, rel=0.02)
    p = DeadReckoning().predict(seg, [a], HORIZONS)[0][-1]
    truth = seg.truth(a + 120, 10)
    assert p is not None and truth is not None and p.alt_ft is not None
    assert p.alt_ft == pytest.approx(truth.alt_ft, abs=1.0)


def test_turn() -> None:
    seg = segment(seconds=300, speed_kt=220, turn_deg_s=3.0)  # a standard-rate turn
    a = T0 + 150
    dr, tr = errors(seg, DeadReckoning(), a), errors(seg, TurnRate(), a)
    assert max(tr) < 5.0
    assert dr[1] > 300 and dr[3] > 4000  # a straight line leaves the circle


def test_turn_left_and_across_north() -> None:
    seg = segment(seconds=250, speed_kt=180, track_deg=20, turn_deg_s=-2.5)
    assert max(errors(seg, TurnRate(), T0 + 100)) < 5.0


def test_turn_rate_is_capped() -> None:
    seg = segment(seconds=200, speed_kt=20, turn_deg_s=12.0, ground=True)
    capped = errors(seg, TurnRate(Limits(max_turn_deg_s=6.0)), T0 + 50)
    free = errors(seg, TurnRate(Limits(max_turn_deg_s=20.0)), T0 + 50)
    assert free[0] < 1.0 < capped[0]


def test_no_answer_without_recent_messages() -> None:
    seg = Segment(
        "de0001",
        [Fix(T0, 41.0, -87.0, 5000.0), Fix(T0 + 1, 41.001, -87.0)],
        [Vel(T0 + 0.5, 200.0, 0.0), Vel(T0 + 0.6, 200.0, None)],
    )
    for name, cls in METHODS.items():
        grid = cls().predict(seg, [T0 - 5, T0 + 0.2, T0 + 30], (10.0,))
        assert grid[0] == [None] and grid[2] == [None], name  # before it, and 29 s stale
        if name == "last_position":
            assert grid[1][0] == Prediction(41.0, -87.0, 5000.0)
        else:
            assert grid[1] == [None], name  # no velocity yet at T0 + 0.2
    p = DeadReckoning().predict(seg, [T0 + 1.0], (10.0,))[0][0]
    assert p is not None and p.alt_ft is None  # no altitude in the last position


@settings(max_examples=25, deadline=None)
@given(
    turn=st.floats(-4, 4),
    track=st.floats(0, 360),
    noise=st.sampled_from([0.0, 20.0]),
    cut=st.floats(20, 180),
)
def test_no_peeking(turn: float, track: float, noise: float, cut: float) -> None:
    """Cutting off everything after the anchor changes no answer."""
    full = segment(
        seconds=200, turn_deg_s=turn, track_deg=track, noise_m=noise, vrate_fpm=-800,
        accel_kt_s=0.0 if turn else 0.5, targets=targets(200, 8_000.0, (track + 90) % 360),
    )  # fmt: skip
    anchor = T0 + cut
    cut_seg = Segment(
        full.icao,
        [f for f in full.fixes if f.t <= anchor],
        [v for v in full.vels if v.t <= anchor],
        [g for g in full.targets if g.t <= anchor],
    )
    anchors = [T0 + 10, anchor]
    for cls in METHODS.values():
        assert cls().predict(full, anchors, HORIZONS) == cls().predict(cut_seg, anchors, HORIZONS)


def test_kalman_spread_and_smoothing() -> None:
    noisy = segment(seconds=600, noise_m=15.0, seed=7, track_deg=300)
    anchors = [T0 + 60 + 10 * k for k in range(50)]
    km = Kalman().predict(noisy, anchors, (10.0, 60.0))
    dr = DeadReckoning().predict(noisy, anchors, (10.0, 60.0))
    inside = 0
    err_k, err_d = [], []
    for a, rk, rd in zip(anchors, km, dr, strict=True):
        truth = noisy.truth(a + 10, 10)
        assert truth is not None
        pk, pd = rk[0], rd[0]
        assert pk is not None and pd is not None and pk.sigma_m is not None
        ek, nk = to_local(truth.lat, truth.lon, pk.lat, pk.lon)
        inside += (ek / pk.sigma_m[0]) ** 2 + (nk / pk.sigma_m[1]) ** 2 <= 5.991
        err_k.append(math.hypot(ek, nk))
        err_d.append(math.hypot(*to_local(truth.lat, truth.lon, pd.lat, pd.lon)))
        assert rk[1] is not None and rk[1].sigma_m is not None
        assert rk[1].sigma_m[0] > pk.sigma_m[0]  # less sure further ahead
    # the truth here is itself a noisy position, so the ellipse should hold at least 95 %
    assert inside / len(anchors) >= 0.9
    assert sum(err_k) < sum(err_d)  # smoothing beats starting from one noisy position


def test_kalman_recentres_on_long_flights() -> None:
    seg = segment(seconds=600, speed_kt=480, track_deg=90)  # 148 km
    assert max(errors(seg, Kalman(), T0 + 590 - 120)) < 3.0


def test_kalman_without_altitude_or_climb() -> None:
    seg = segment(seconds=60, alt_ft=None, ground=True, speed_kt=15)
    p = Kalman().predict(seg, [T0 + 30], (10.0,))[0][0]
    assert p is not None and p.alt_ft is None


def test_turn_decay_on_a_turn_that_ends() -> None:
    # a 3 deg/s turn of 90 deg, then straight; predicted 5 s before the turn ends
    seg = segment(seconds=300, speed_kt=220, turn_deg_s=3.0, turn_for_s=30.0, track_deg=10)
    a = T0 + 25
    tr, td, dr = (errors(seg, m, a) for m in (TurnRate(), TurnDecay(decay_s=5.0), DeadReckoning()))
    assert td[2] < dr[2] / 3 and td[2] < tr[2] / 10


def test_turn_decay_equals_the_others_where_they_are_exact() -> None:
    straight = segment(seconds=300, track_deg=200, vrate_fpm=900)
    assert max(errors(straight, TurnDecay(), T0 + 100.3)) < 2.0
    steady = segment(seconds=300, speed_kt=200, turn_deg_s=2.0)
    assert max(errors(steady, TurnDecay(decay_s=1e9), T0 + 120)) < 5.0
    wobble = segment(seconds=300, speed_kt=200, turn_deg_s=0.3)  # under the dead band
    straight_line = errors(wobble, DeadReckoning(), T0 + 120)
    assert errors(wobble, TurnDecay(), T0 + 120) == pytest.approx(straight_line, abs=0.5)


def alt_error(seg: Segment, method: object, anchor: float, h: float) -> float:
    p = method.predict(seg, [anchor], (h,))[0][0]  # type: ignore[attr-defined]
    truth = seg.truth(anchor + h, 10)
    assert p is not None and truth is not None and p.alt_ft is not None
    assert truth.alt_ft is not None
    return p.alt_ft - truth.alt_ft


def test_intent_levels_off() -> None:
    climb = segment(seconds=300, vrate_fpm=2000, alt_ft=9000, level_at_ft=11_000,
                    targets=targets(300, 11_000.0, None))  # fmt: skip
    a = T0 + 30  # 30 s before it reaches 11,000 ft
    assert alt_error(climb, DeadReckoning(), a, 120) == pytest.approx(3000, abs=5)
    assert alt_error(climb, Intent(), a, 120) == pytest.approx(0, abs=5)
    descent = segment(seconds=300, vrate_fpm=-1500, alt_ft=9000, level_at_ft=7000,
                      targets=targets(300, 7000.0, None))  # fmt: skip
    assert alt_error(descent, Intent(), a, 120) == pytest.approx(0, abs=5)


def test_intent_ignores_a_level_it_moves_away_from() -> None:
    # selected altitude below while climbing (e.g. not yet reset): keep climbing
    climb = segment(seconds=300, vrate_fpm=2000, targets=targets(300, 5000.0, None))
    assert alt_error(climb, Intent(), T0 + 30, 60) == pytest.approx(0, abs=5)
    stale = segment(seconds=300, vrate_fpm=2000, targets=targets(5, 10_500.0, None))
    assert alt_error(stale, Intent(), T0 + 60, 60) == pytest.approx(0, abs=5)  # 55 s old


def test_intent_turn_stops_at_the_selected_heading() -> None:
    seg = segment(seconds=300, speed_kt=220, turn_deg_s=3.0, turn_for_s=30.0, track_deg=10,
                  targets=targets(300, None, 100.0))  # fmt: skip
    a = T0 + 20
    assert max(errors(seg, Intent(), a)) < 25.0
    assert errors(seg, TurnDecay(), a)[3] > 1000
    no_heading = Intent(heading=False)
    assert errors(seg, no_heading, a) == pytest.approx(errors(seg, TurnDecay(), a), abs=1.0)


def test_intent_heading_behind_or_without_a_turn_is_ignored() -> None:
    behind = segment(seconds=300, speed_kt=220, turn_deg_s=3.0, turn_for_s=30.0,
                     targets=targets(300, None, 300.0))  # fmt: skip
    a = T0 + 20
    assert errors(behind, Intent(), a) == pytest.approx(errors(behind, TurnDecay(), a), abs=1.0)
    straight = segment(seconds=300, track_deg=45, targets=targets(300, None, 135.0))
    assert max(errors(straight, Intent(), T0 + 100)) < 2.0  # never starts a turn


def test_intent_follows_the_speed_trend() -> None:
    faster = segment(seconds=300, speed_kt=180, accel_kt_s=1.0, track_deg=270)
    a = T0 + 60
    assert max(errors(faster, Intent(accel_decay_s=1e9), a)) < 3.0
    assert errors(faster, DeadReckoning(), a)[3] > 3000  # 120 s at +1 kt/s: 3.7 km
    # fading over 10 s adds about a * 10 s of speed: a * 10 * (120 - 10) = 566 m less error
    saved = errors(faster, DeadReckoning(), a)[3] - errors(faster, Intent(), a)[3]
    assert saved == pytest.approx(566, abs=60)
    off = Intent(speed=False, altitude=False, heading=False)
    assert errors(faster, off, a) == pytest.approx(errors(faster, TurnDecay(), a), abs=0.5)


def test_targets_found_by_time() -> None:
    seg = Segment(
        "de0001",
        [Fix(T0, 41.0, -87.0), Fix(T0 + 30, 41.0, -87.0)],
        [],
        [Target(T0 + 1, 5000.0), Target(T0 + 2, 6000.0, 90.0)],
    )
    assert seg.last_target(T0 + 0.5, 10) is None
    assert seg.last_target(T0 + 2, 10) == Target(T0 + 2, 6000.0, 90.0)
    assert seg.last_target(T0 + 13, 10) is None
