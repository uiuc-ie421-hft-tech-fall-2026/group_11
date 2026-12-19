"""The predicted path the globe draws (Phase 15, plan 04)."""

from __future__ import annotations

import pytest

from adsb_trust.predict.forecast import TYPICAL_ERROR_M, forecast, horizons
from adsb_trust.predict.track import Segment, Target

from .helpers import T0, segment, targets


def test_horizons_include_the_scored_ones() -> None:
    assert horizons(120, 25) == [10, 25, 30, 50, 60, 75, 100, 120]
    assert horizons(20, 5) == [5, 10, 15, 20]
    assert set(TYPICAL_ERROR_M) <= set(horizons(120, 7))


def test_autopilot_settings_and_ground() -> None:
    tgts = [Target(g.t, 10_816.0, 95.0, 11_000.0) for g in targets(100, None, None)]
    body = forecast(segment(seconds=100, vrate_fpm=1500, targets=tgts), T0 + 90, 60, 30)
    assert body["autopilot"] == {"selected_alt_ft": 11_000.0, "selected_heading_deg": 95.0}
    assert [p["h"] for p in body["points"]] == [10, 30, 60]
    assert body["from"]["ground"] is False
    only_alt = [Target(T0 + 1, 5000.0, None, 5000.0)]
    body = forecast(segment(seconds=20, targets=only_alt), T0 + 10, 10, 10)
    assert body["autopilot"] == {"selected_alt_ft": 5000.0}
    taxi = forecast(segment(seconds=60, ground=True, speed_kt=15, alt_ft=None), T0 + 30, 10, 10)
    assert "alt_ft" not in taxi["from"] and "alt_ft" not in taxi["points"][0]
    assert taxi["from"]["ground"] is True and "autopilot" not in taxi


def test_no_points_without_recent_speed() -> None:
    seg = segment(seconds=60)
    no_speed = Segment(seg.icao, seg.fixes, [])
    body = forecast(no_speed, T0 + 30)
    assert body["points"] == [] and "no speed in the last 10 s" in body["reason"]
    assert "from" not in body
    assert forecast(seg, T0 + 30)["points"][0]["h"] == 5
    assert forecast(seg, T0 + 30)["t"] == pytest.approx(T0 + 30)
