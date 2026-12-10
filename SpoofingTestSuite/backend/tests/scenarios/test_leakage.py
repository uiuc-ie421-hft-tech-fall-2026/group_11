import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.schema.observation import Observation
from spoof_suite.cli import app
from spoof_suite.scenarios import leakage as L
from spoof_suite.scenarios.build import scenario_dirs


def _obs(i: int, t: float, **kw: object) -> Observation:
    return Observation(v=1, id=i, t=t, src="sim", icao="abc123", kind="position", **kw)  # type: ignore[arg-type]


def test_decimals() -> None:
    assert L._decimals(1.0) == 0
    assert L._decimals(41.123) == 3
    assert L._decimals(1e-7) == 10


def test_features_shapes_and_values() -> None:
    msgs = [_obs(i, 10.0 + i * 0.5, lat=41.12, lon=-87.5) for i in range(4)]
    f, t = L._features(msgs)
    assert len(f) == len(L.FIELD_NAMES) + len(L.DECIMAL_NAMES) + len(L.KINDS) + 2
    assert f[L.FIELD_NAMES.index("lat")] == 1.0
    assert f[L.FIELD_NAMES.index("gs_kt")] == 0.0
    assert f[len(L.FIELD_NAMES) + L.DECIMAL_NAMES.index("lat")] == 2.0
    assert f[len(L.FIELD_NAMES) + L.DECIMAL_NAMES.index("gs_kt")] == -1.0
    assert t[0] == pytest.approx(4 / 1.5) and t[1] == pytest.approx(0.5)
    one, timing = L._features(msgs[:1])
    assert timing[0] == 1.0


def test_leaky_control_only_touches_positives() -> None:
    o = _obs(0, 12.345, lat=41.123456, lon=-87.654321)
    assert L.leaky_control(o, False) is o
    c = L.leaky_control(o, True)
    assert (c.t, c.lat, c.lon) == (12.0, 41.12, -87.65)
    assert L.leaky_control(replace(o, lat=None, lon=None), True).lat is None


def _rows(leak: float, n_scen: int = 8, seed: int = 0) -> list[L.GroupRow]:
    """Synthetic chunks; positives get +leak on the first decimal feature."""
    rng = np.random.default_rng(seed)
    rows = []
    width = len(L.FIELD_NAMES) + len(L.DECIMAL_NAMES) + len(L.KINDS) + 2
    for s in range(n_scen):
        for k in range(40):
            pos = k < 4
            f = rng.normal(size=width).tolist()
            if pos:
                f[len(L.FIELD_NAMES)] += leak
            rows.append(
                L.GroupRow(
                    f"s{s}",
                    f"{k:06x}",
                    "position",
                    pos,
                    "ghost" if pos else None,
                    f,
                    rng.normal(size=3).tolist(),
                )
            )
    return rows


def test_probe_detects_leak_and_passes_clean_rows() -> None:
    assert L.probe(_rows(6.0))["ghost"]["status"] == "fail"
    clean = L.probe(_rows(0.0, n_scen=16))["ghost"]
    assert clean["status"] == "pass" and clean["auroc"] <= L.GATE


def test_cell_insufficient_and_modified_types() -> None:
    rows = _rows(0.0, n_scen=1)
    assert L.probe(rows)["ghost"]["status"] == "insufficient"
    for r in rows:
        if r.positive:
            r.attack_type = "drift"
    cell = L._cell(_rows(0.0) + rows, "drift", 0)
    assert cell["status"] == "insufficient"
    rows = _rows(6.0)
    for r in rows:
        if r.positive:
            r.attack_type = "drift"
    assert L._cell(rows, "drift", 0)["status"] == "fail"


def test_oof_scores_degenerate() -> None:
    rows = _rows(0.0, n_scen=1)
    assert np.isnan(L._oof_scores(rows, True, 0)).all()


def test_report_json() -> None:
    r = L.ProbeReport(cells={"ghost": {"status": "pass"}}, control=0.95)
    data = json.loads(r.to_json())
    assert data["gate"] == L.GATE and data["control"] == 0.95 and data["passed"] is True


def test_run_probe_on_tiny_suite(tiny_suite: Path) -> None:
    dirs = [d for _, d in scenario_dirs(tiny_suite)]
    rows = L.load_groups(dirs[0])
    assert any(r.positive and r.attack_type == "ghost" for r in rows)
    assert all(r.kind in L.KINDS for r in rows)
    report = L.run_probe(dirs)
    assert report.control is not None and report.control >= L.CONTROL_MIN
    assert report.cells["ghost"]["status"] in ("pass", "insufficient")
    assert report.cells["ghost"].get("auroc", 0.0) <= L.GATE
    assert report.passed


def test_cli_leakage_probe(
    tmp_path: Path, tiny_suite: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "probe.json"
    res = CliRunner().invoke(app, ["leakage-probe", str(tiny_suite), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "passed" in res.output and json.loads(out.read_text())["passed"] is True

    def failing(dirs: list[Path], seed: int = 0) -> L.ProbeReport:
        return L.ProbeReport(cells={"ghost": {"status": "fail", "auroc": 0.9}}, passed=False)

    monkeypatch.setattr(L, "run_probe", failing)
    res = CliRunner().invoke(app, ["leakage-probe", str(tiny_suite)])
    assert res.exit_code == 1 and "FAILED" in res.output
