import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.calib import sim
from adsb_trust.calib.geo import C_M_S
from adsb_trust.calib.inputs import CalibError, load_config
from adsb_trust.calib.run import calibrate, errors_against
from adsb_trust.calib.solve import Differences, SolveOptions, solve
from adsb_trust.cli import app

RUN = CliRunner()


def solved(  # type: ignore[type-arg]
    tmp_path: Path,
    cfg: sim.SimConfig,
    heights: bool = True,
    options: SolveOptions | None = None,
) -> tuple[dict, dict]:
    r = sim.write_sim(cfg, tmp_path)
    c = load_config(tmp_path / "calibration.toml")
    if not heights:
        c = replace(c, others=tuple(replace(a, alt_m=None) for a in c.others))
    report = calibrate(c, r.captures, options)
    return report, errors_against(report, r.truth)


@pytest.mark.parametrize("scenario", ["airport", "downtown"])
@pytest.mark.parametrize("shared", [False, True])
def test_true_position_is_within_the_error_bars(
    tmp_path: Path, scenario: str, shared: bool
) -> None:
    cfg = replace(sim.scenario(scenario, gates=16), seconds=300.0, shared_clock=shared)
    report, errors = solved(tmp_path, cfg)
    assert len(report["parked"]) == 16
    for a in report["antennas"]:
        assert a["status"] != "failed" and a["other_positions_enu_m"] == []
        for err, sigma in zip(errors[a["name"]], a["sigma_enu_m"], strict=True):
            assert abs(err) < 3 * sigma
        assert a["timing_sigma_ns"] == pytest.approx(78, rel=0.15)  # 50 ns and half a tick, twice


def test_perfect_data_gives_the_exact_position() -> None:
    rng = np.random.default_rng(1)
    places = np.column_stack([rng.uniform(-2e3, 2e3, (8, 2)), np.full(8, -30.0)])
    true = np.array([700.0, -900.0, 15.0])
    who = np.tile(np.arange(8), 20)
    t = np.linspace(0, 100, len(who))
    path = np.linalg.norm(places - true, axis=1) - np.linalg.norm(places, axis=1)
    lag = path[who] / C_M_S + 3e-6 + 1e-9 * t
    opt = SolveOptions(position_sigma_m=0.01, path_sigma_s=1e-12)
    (s,) = solve(places, [Differences(who, t, lag, (15.0, 0.1))], opt)
    assert s.enu == pytest.approx(true, abs=0.05)


def test_reflections_do_not_pull_the_answer() -> None:
    rng = np.random.default_rng(2)
    places = np.column_stack([rng.uniform(-2e3, 2e3, (10, 2)), np.full(10, -30.0)])
    true = np.array([700.0, -900.0, 15.0])
    who = np.tile(np.arange(10), 100)
    t = np.linspace(0, 300, len(who))
    path = np.linalg.norm(places - true, axis=1) - np.linalg.norm(places, axis=1)
    lag = path[who] / C_M_S + rng.normal(0, 100e-9, len(who))
    late = rng.random(len(who)) < 0.1
    lag[late] += rng.uniform(1e-6, 5e-6, late.sum())  # reflected copies arrive late
    (s,) = solve(places, [Differences(who, t, lag, (15.0, 1.0))])
    assert np.all(np.abs(s.enu - true) < 3 * s.sigma)


def test_more_antennas_help_each_other(tmp_path: Path) -> None:
    """Holds when aircraft position errors dominate, because all antennas share those."""
    cfg = replace(sim.scenario("airport"), seconds=300.0, path_error_s=0.0)
    opt = SolveOptions(path_sigma_s=1e-9)
    many, _ = solved(tmp_path / "many", cfg, options=opt)
    one, _ = solved(tmp_path / "one", replace(cfg, antennas=cfg.antennas[:2]), options=opt)
    assert many["antennas"][0]["sigma_enu_m"][0] < 0.7 * one["antennas"][0]["sigma_enu_m"][0]


def test_missing_height_is_reported(tmp_path: Path) -> None:
    cfg = replace(sim.scenario("airport"), seconds=200.0)
    report, _ = solved(tmp_path, cfg, heights=False)
    for a in report["antennas"]:
        assert a["status"] == "weak" and "no height given" in a["notes"][0]


def test_poor_geometry_is_reported(tmp_path: Path) -> None:
    """Gates of one far airport are all in the same direction."""
    cfg = replace(sim.scenario("downtown"), seconds=200.0)
    cfg = replace(cfg, gates=tuple(sim.ring_of_gates(sim.ORD, 8, 0)))
    report, _ = solved(tmp_path, cfg)
    assert all(a["status"] == "weak" for a in report["antennas"])


def test_one_bad_capture_does_not_stop_the_others(tmp_path: Path) -> None:
    sim.write_sim(replace(sim.scenario("airport"), seconds=200.0), tmp_path)
    (tmp_path / "A2.beast").write_bytes(b"")
    out = tmp_path / "r.json"
    args = ["calib", "solve", str(tmp_path / "calibration.toml"), "--out", str(out)]
    res = RUN.invoke(app, [*args, "--truth", str(tmp_path / "truth.json")])
    assert res.exit_code == 1 and "A2: FAILED: no usable messages" in res.output
    got = {a["name"]: a for a in json.loads(out.read_text())["antennas"]}
    assert got["A2"]["status"] == "failed" and "enu_m" not in got["A2"]
    assert "error_enu_m" in got["A1"] and "error_enu_m" in got["A3"]


def test_too_few_aircraft(tmp_path: Path) -> None:
    report, errors = solved(tmp_path, replace(sim.scenario("airport", gates=3), seconds=100.0))
    assert errors == {}
    assert all("at least 4" in a["reason"] for a in report["antennas"])
    none = Differences(np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0))
    with pytest.raises(CalibError, match="0 parked"):
        solve(np.zeros((0, 3)), [none])


def test_solve_cli_success_and_missing_file(tmp_path: Path) -> None:
    sim.write_sim(replace(sim.scenario("airport"), seconds=100.0), tmp_path)
    cfg = str(tmp_path / "calibration.toml")
    res = RUN.invoke(app, ["calib", "solve", cfg])
    assert res.exit_code == 0 and "12 parked aircraft" in res.output, res.output
    (tmp_path / "A1.beast").unlink()
    assert RUN.invoke(app, ["calib", "solve", cfg]).exit_code == 2
