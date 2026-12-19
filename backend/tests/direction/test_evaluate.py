import json
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.direction.check import Settings
from adsb_trust.direction.evaluate import (
    ATTACKS,
    Attack,
    attacked,
    choose,
    evaluate,
    residuals,
    summary,
)
from adsb_trust.direction.model import track

from .helpers import ANT, rows, write


def test_honest_aircraft_pass_and_fakes_are_caught() -> None:
    tr = track(rows(planes=24), ANT)
    got = evaluate(ANT, tr)
    d = got["direction"]
    assert d["honest"]["flagged"] <= 0.05 and 0 < d["honest"]["judged"] <= 1
    for name in ("claim turned 90 deg", "ground transmitter 2 km", "ground transmitter 15 km"):
        assert d["fakes"][name]["aircraft_flagged_by_120s"] >= 0.9, name
    assert d["median_abs_residual_deg"]["used"] <= d["median_abs_residual_deg"]["plain_model"] + 1
    st = got["strength"]
    assert st["path_loss"]["exponent"] == pytest.approx(2.0, abs=0.2)
    assert st["honest"]["flagged"] <= 0.05
    loud = next(v for k, v in st["fakes"].items() if "loud" in k)
    assert loud["flagged"] > 0.5
    assert got["aircraft"]["chosen_on"] + got["aircraft"]["reported_on"] == 24


def test_attacks_settings_and_summaries() -> None:
    tr = track(rows(planes=4, seconds=30), ANT)
    honest = residuals(ANT, tr)
    assert np.std(honest) == pytest.approx(15, abs=3)
    same = attacked(ANT, tr, Attack("none", "rotate", angle_deg=0.0))
    assert same == pytest.approx(honest)
    with pytest.raises(ValueError, match="unknown attack"):
        attacked(ANT, tr, Attack("x", "teleport"))
    s = choose(ANT, tr, ATTACKS[:1], windows_s=(30.0,), min_ranges_km=(0.0,))
    assert (s.window_s, s.min_range_km) == (30.0, 0.0) and -1 <= s.min_score <= 1
    with pytest.raises(ValueError, match="enough messages"):
        choose(ANT, tr, ATTACKS, base=Settings(min_messages=10_000))
    no_level = track([{k: v for k, v in r.items() if k != "level_db"} for r in rows(planes=6)], ANT)
    assert "strength" not in evaluate(ANT, no_level, correct=False)
    checks = [("a", 10.0, False), ("a", 60.0, True), ("b", 10.0, False), ("b", 200.0, True)]
    got = summary(checks, all_checks=8)
    assert (got["judged"], got["flagged"], got["flagged_after_10s"]) == (0.5, 0.5, 0.0)
    assert (got["aircraft_flagged_by_60s"], got["aircraft_flagged_by_300s"]) == (0.5, 1.0)
    assert summary([])["flagged"] is None and summary([])["aircraft_flagged_by_60s"] is None


def test_cli(tmp_path: Path) -> None:
    measured, fit = write(tmp_path, rows(planes=16, seconds=90))
    out = tmp_path / "eval.json"
    res = CliRunner().invoke(
        app, ["direction", "evaluate", str(measured), "--fit", str(fit), "--out", str(out)]
    )
    assert res.exit_code == 0, res.output
    assert "honest aircraft (false alarms)" in res.output and "Strength" in res.output
    assert "median phase error" in res.output
    assert json.loads(out.read_text())["direction"]["settings"]["window_s"] in (30.0, 60.0, 120.0)
    checks = tmp_path / "checks.jsonl"
    res = CliRunner().invoke(
        app, ["direction", "check", str(measured), "--fit", str(fit), "--out", str(checks)]
    )
    assert res.exit_code == 0, res.output
    lines = [json.loads(x) for x in checks.read_text().splitlines()]
    assert {x["state"] for x in lines} <= {"consistent", "unknown", "inconsistent"}
    assert sum(x["state"] == "consistent" for x in lines) > 0.9 * sum(
        x["state"] != "unknown" for x in lines
    )
    assert all("luck" in x for x in lines if x["state"] != "unknown")
    again = tmp_path / "again.jsonl"
    res = CliRunner().invoke(
        app,
        [
            "direction",
            "check",
            str(measured),
            "--fit",
            str(fit),
            "--settings",
            str(out),
            "--out",
            str(again),
        ],
    )
    assert res.exit_code == 0, res.output
    assert again.read_text().count("\n") == len(lines)
    (tmp_path / "few").mkdir()
    few, fit2 = write(tmp_path / "few", [])
    res = CliRunner().invoke(app, ["direction", "evaluate", str(few), "--fit", str(fit2)])
    assert res.exit_code == 2 and "error:" in res.output
