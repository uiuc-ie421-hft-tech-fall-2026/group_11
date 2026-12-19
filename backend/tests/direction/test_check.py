import math
from pathlib import Path

import numpy as np
import pytest

from adsb_trust.direction.check import Settings, Verdict, luck, verdict, window
from adsb_trust.direction.model import Antennas, Correction, fit_correction, track, wrap
from adsb_trust.direction.strength import fit_path_loss
from adsb_trust.geometry.frame import FT, enu, phase_deg, unit

from .helpers import ANT, SITE, rows, write


def test_expected_phase_is_the_geometry_model(tmp_path: Path) -> None:
    _, fit = write(tmp_path, [])
    ant = Antennas.from_fit(fit)
    assert ant == ANT
    p = enu(SITE, 41.95, -87.5, 20000 * FT)
    assert ant.expected_deg(np.array([p]))[0] == pytest.approx(
        phase_deg(ant.baseline_m, unit(p), 270.0)
    )
    assert list(wrap(np.array([190.0, -190.0]))) == pytest.approx([-170.0, 170.0])


def test_track_keeps_usable_airborne_messages() -> None:
    good = rows(planes=2, seconds=3)
    first = good[0]
    bad = [
        dict(first, stream="rx3"),
        dict(first, ground=True),
        {k: v for k, v in first.items() if k != "alt_ft"},
        {k: v for k, v in first.items() if k not in ("lat", "lon")},
        dict(first, coherence=0.3),
        dict(first, lat=SITE[0], lon=SITE[1], alt_ft=SITE[2] / FT),
    ]
    tr = track([*bad, *good], ANT)
    assert len(tr) == len(good)
    groups = tr.aircraft()
    assert [g[0] for g in groups] == ["de0400", "de0401"]
    assert all(np.all(np.diff(tr.t[sl]) > 0) for _, sl in groups)
    assert tr.take(tr.icao == "de0401").aircraft()[0][1] == slice(
        0, groups[1][1].stop - groups[1][1].start
    )
    no_level = track([{k: v for k, v in first.items() if k != "level_db"}], ANT)
    assert math.isnan(no_level.level[0])


def test_luck_is_the_v_test_tail() -> None:
    assert luck(10, 0.0) == pytest.approx(0.5)
    assert luck(50, 0.5) == pytest.approx(0.5 * math.erfc(5 / math.sqrt(2)))
    assert luck(10, -1.0) > 0.99


def test_verdicts() -> None:
    s = Settings(min_score=0.5, min_messages=4, min_range_km=20.0)
    far = np.full(4, 50.0)
    assert verdict(np.array([1.0, 2.0, 3.0]), far[:3], s).state == "unknown"
    assert verdict(np.zeros(0), far[:0], s) == Verdict("unknown", 0, None, None)
    ok = verdict(np.array([1.0, -20.0, 10.0, 5.0]), far, s)
    assert ok.state == "consistent" and ok.score is not None and ok.score > 0.9
    assert ok.luck is not None and ok.luck < 0.01
    bad = verdict(np.array([100.0, -120.0, 170.0, 5.0]), far, s)
    assert bad.state == "inconsistent" and bad.score is not None and bad.score < 0
    near = verdict(np.array([1.0, -20.0, 10.0, 5.0]), np.full(4, 5.0), s)
    assert near.state == "unknown" and near.score is not None and near.luck is None
    t = np.array([0.0, 1.0, 2.0, 3.0])
    assert window(t, 2.0, 1.5) == slice(1, 3)


def test_path_loss_fit_ignores_outliers() -> None:
    rng = np.random.default_rng(0)
    r = rng.uniform(5, 100, 2000)
    level = -10 - 20 * np.log10(r) + rng.normal(0, 2, len(r))
    level[:50] += 30  # a few far too loud
    level[50] = np.nan
    pl = fit_path_loss(r, level)
    assert (pl.p0_db, pl.exponent, pl.spread_db) == pytest.approx((-10, 2.0, 2.0), abs=0.3)
    assert pl.excess_db(np.array([10.0]), np.array([-20.0]))[0] == pytest.approx(10.0, abs=0.5)
    with pytest.raises(ValueError, match="at least 3"):
        fit_path_loss(np.array([1.0, 2.0]), np.array([0.0, 0.0]))


def test_correction_learns_a_turn_by_direction() -> None:
    tr = track(rows(planes=30, noise_deg=5.0), ANT)
    az = np.degrees(np.arctan2(tr.p[:, 0], tr.p[:, 1]))
    turned = type(tr)(tr.icao, tr.t, tr.p, wrap(tr.phase + 60 * np.sin(np.radians(az))), tr.level)
    plain = np.abs(wrap(turned.phase - ANT.expected_deg(tr.p)))
    fixed = fit_correction(ANT, turned, order=4)
    assert fixed.correction is not None
    assert np.median(np.abs(wrap(turned.phase - fixed.expected_deg(tr.p)))) < 0.3 * np.median(plain)
    again = Correction.from_json(fixed.correction.to_json())
    assert again.deg(tr.p[:5]) == pytest.approx(fixed.correction.deg(tr.p[:5]), abs=1e-3)
    with pytest.raises(ValueError, match="no messages"):
        fit_correction(ANT, tr.take(np.zeros(len(tr), dtype=bool)))
