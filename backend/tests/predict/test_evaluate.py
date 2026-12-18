"""Scoring (Phase 15): truth, common cases, along and across track, phases, report."""

from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from adsb_trust.predict.evaluate import (
    EvalConfig,
    anchors,
    format_table,
    phase,
    report_json,
    score,
    summarise,
)
from adsb_trust.predict.geo import to_geo
from adsb_trust.predict.methods import DeadReckoning, Grid, Kalman, LastPosition, TurnRate
from adsb_trust.predict.track import Fix, Segment, Vel

from .helpers import T0, segment

CFG = EvalConfig(horizons=(10.0, 60.0))


class Offset:
    """Predicts the true position moved by a fixed (east, north): known errors."""

    def __init__(self, name: str, east: float, north: float, alt: float | None = None) -> None:
        self.name, self.east, self.north, self.alt = name, east, north, alt

    def predict(self, seg: Segment, times: Sequence[float], horizons: Sequence[float]) -> Grid:
        from adsb_trust.predict.methods import Prediction

        out: Grid = []
        for a in times:
            row = []
            for h in horizons:
                truth = seg.truth(a + h, 10)
                if truth is None or a < seg.start + 20:  # silent for the first 20 s
                    row.append(None)
                    continue
                lat, lon = to_geo(truth.lat, truth.lon, self.east, self.north)
                alt = None if self.alt is None or truth.alt_ft is None else truth.alt_ft + self.alt
                row.append(Prediction(lat, lon, alt))
            out.append(row)
        return out


def test_anchors_are_multiples() -> None:
    seg = Segment("de0001", [Fix(T0 + 3, 41.0, -87.0), Fix(T0 + 41, 41.0, -87.0)])
    assert anchors(seg, 10) == [T0 + 10, T0 + 20, T0 + 30, T0 + 40]


def test_along_and_across_track() -> None:
    seg = segment(seconds=120, track_deg=90.0)  # flying east
    ahead_right = Offset("a", east=30.0, north=-40.0, alt=-200.0)  # 30 m ahead, 40 m right
    scored = score([seg], [ahead_right], CFG)
    s = scored.samples[0]
    assert s.err_m == pytest.approx(50.0, abs=0.01)
    assert s.along_m == pytest.approx(30.0, abs=0.01)
    assert s.cross_m == pytest.approx(40.0, abs=0.01)
    assert s.err_ft == pytest.approx(-200.0)
    assert s.inside95 is None and s.phase == "level"


def test_compared_on_common_cases_only() -> None:
    seg = segment(seconds=120)
    lp = LastPosition()
    late = Offset("late", 0.0, 0.0)
    scored = score([seg], [lp, late], CFG)
    first = min(s.anchor for s in scored.samples)
    assert first >= seg.start + 20  # "late" did not answer before that
    assert scored.answered["last_position"] > scored.answered["late"]
    # 13 anchors (T0..T0+120); 10 s ahead known for 12 of them, 60 s ahead for 7
    assert scored.possible == 19
    assert scored.aircraft == scored.segments == 1


def test_phases_from_the_past() -> None:
    cfg = EvalConfig()
    assert phase(segment(seconds=60, ground=True, speed_kt=10), T0 + 30, cfg) == "ground"
    assert phase(segment(seconds=60, turn_deg_s=3.0), T0 + 30, cfg) == "turning"
    assert phase(segment(seconds=60, vrate_fpm=1200), T0 + 30, cfg) == "climb"
    assert phase(segment(seconds=60, vrate_fpm=-1200), T0 + 30, cfg) == "descent"
    assert phase(segment(seconds=60), T0 + 30, cfg) == "level"
    no_vel = Segment("de0001", [Fix(T0, 41.0, -87.0), Fix(T0 + 1, 41.0, -87.0)])
    assert phase(no_vel, T0 + 1, cfg) is None
    no_vrate = Segment(
        "de0001", [Fix(T0, 41.0, -87.0), Fix(T0 + 1, 41.0, -87.0)], [Vel(T0 + 0.5, 200.0, 90.0)]
    )
    assert phase(no_vrate, T0 + 1, cfg) is None


def test_report_is_the_same_every_run(tmp_path: object) -> None:
    segs = [
        segment(icao="de0002", seconds=400, turn_deg_s=2.0, noise_m=10.0, seed=3),
        segment(icao="de0001", seconds=400, vrate_fpm=-1500),
        segment(icao="de0003", seconds=200, ground=True, speed_kt=12, alt_ft=None),
    ]
    names = ["last_position", "dead_reckoning", "turn_rate", "kalman"]
    window = {"since": T0, "until": T0 + 400}
    reports = []
    for order in (segs, segs[::-1]):
        methods = [LastPosition(), DeadReckoning(), TurnRate(), Kalman()]
        scored = score(order, methods, CFG)
        rows = summarise(scored, names, CFG)
        reports.append(json.dumps(report_json(scored, rows, CFG, window), sort_keys=True))
    assert reports[0] == reports[1]
    data = json.loads(reports[0])
    assert data["aircraft"] == 3 and data["answered"]["kalman"] > 0.9
    phases = {r["phase"] for r in data["rows"]}
    assert phases == {"all", "ground", "turning", "descent"}
    kalman_rows = [r for r in data["rows"] if r["method"] == "kalman"]
    assert all("inside95" in r for r in kalman_rows)
    ground = [r for r in data["rows"] if r["phase"] == "ground"]
    assert all("alt_p50_ft" not in r and r["n_alt"] == 0 for r in ground)  # unknown, left out
    turning = {
        r["method"]: r for r in data["rows"] if r["phase"] == "turning" and r["horizon"] == 60
    }
    assert turning["turn_rate"]["p50_m"] < turning["dead_reckoning"]["p50_m"] / 5
    table = format_table(
        summarise(score(segs, [Kalman(), LastPosition()], CFG), ["kalman", "last_position"], CFG)
    )
    assert table.splitlines()[0].startswith("| horizon (s) |")
    assert "| 60 | ground | last_position |" in table and " % |" in table


def test_nothing_to_score() -> None:
    scored = score([], [LastPosition()], CFG)
    assert summarise(scored, ["last_position"], CFG) == []
    data = report_json(scored, [], CFG, {})
    assert data["answered"] == {"last_position": None} and data["rows"] == []
    short = Segment("de0001", [Fix(T0 + 1, 41.0, -87.0), Fix(T0 + 2, 41.0, -87.0)])
    assert score([short], [LastPosition()], CFG).possible == 0
