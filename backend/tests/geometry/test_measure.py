import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift.config import load_config
from adsb_trust.drift.measure import Difference, MeasureStats, Message
from adsb_trust.geometry.frame import FT, enu, phase_deg, unit, wrap_deg
from adsb_trust.geometry.measure import Summary, measure, rows
from adsb_trust.geometry.positions import Fix, Located
from adsb_trust.geometry.simulate import GeoSimConfig, write_geo_sim
from adsb_trust.iq.traffic import acquisition_squitter


def need_readsb() -> None:
    if shutil.which("readsb") is None:
        pytest.skip("readsb not on PATH (scripts/build-decoders.sh)")


def test_every_message_matches_the_geometry(tmp_path: Path) -> None:
    """Measured phase of airborne aircraft equals the plane-wave phase from their position."""
    need_readsb()
    sim = GeoSimConfig(planes=4, seconds=10.0, seed=3)
    write_geo_sim(sim, tmp_path)
    truth = json.loads((tmp_path / "truth.json").read_text())
    stats = MeasureStats()
    got = list(measure(load_config(tmp_path / "drift.toml"), stats))
    assert stats.measured == truth["bursts"] and stats.too_late == 0
    a, b = sim.antennas
    base = tuple(x - y for x, y in zip(b.offset_m, a.offset_m, strict=True))
    located = [r for r in got if "lat" in r]
    assert len(located) >= 0.85 * len(got)
    res = []
    for r in located:
        u = unit(enu(sim.site, r["lat"], r["lon"], r["alt_ft"] * FT))
        res.append(wrap_deg(r["phase_deg"] - phase_deg(base, u, b.phase_deg - a.phase_deg)))
    assert abs(np.mean(res)) < 0.5 and np.std(res) < 1.0 and np.max(np.abs(res)) < 4.0
    assert all(r["coherence"] > 0.95 for r in got)


def test_rows_leave_unknowns_out() -> None:
    d = Difference(10.0, -1.0, 2.0, 0.99)
    m = Message(1.0, "de0001", bytes.fromhex(acquisition_squitter(0xDE0001)), {"rx2": d})
    (row,) = rows(Located(m, None))
    assert row == {
        "t": 1.0,
        "icao": "de0001",
        "stream": "rx2",
        "phase_deg": 10.0,
        "gain_db": -1.0,
        "time_ns": 2.0,
        "coherence": 0.99,
    }
    (row,) = rows(Located(m, Fix(1.0, 41.98, -87.9, None, True)))
    assert row["ground"] is True and row["position"] == "interpolated" and "alt_ft" not in row
    s = Summary()
    s.add(row)
    assert (s.rows, s.located, s.own, s.coherent) == (1, 1, 0, 1)


def test_cli_sim_and_measure_are_repeatable(tmp_path: Path) -> None:
    need_readsb()
    runner = CliRunner()
    res = runner.invoke(app, ["geometry", "sim", str(tmp_path), "--planes", "2", "--seconds", "6"])
    assert res.exit_code == 0, res.output
    outs = []
    for name in ("a.jsonl", "b.jsonl"):
        args = ["geometry", "measure", str(tmp_path / "drift.toml"), "--out", str(tmp_path / name)]
        res = runner.invoke(app, args)
        assert res.exit_code == 0, res.output
        assert "0 came too late" in res.output and "from 2 aircraft" in res.output
        outs.append((tmp_path / name).read_bytes())
    assert outs[0] == outs[1] and outs[0]


def test_cli_reports_a_bad_config(tmp_path: Path) -> None:
    bad = tmp_path / "drift.toml"
    bad.write_text('reference = "rx9"\n')
    res = CliRunner().invoke(app, ["geometry", "measure", str(bad)])
    assert res.exit_code == 2 and "error:" in res.output
