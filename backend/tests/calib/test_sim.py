import json
import tomllib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.calib.geo import C_M_S, LocalFrame
from adsb_trust.calib.sim import CLOCK_HZ, SimAntenna, scenario, simulate, write_sim
from adsb_trust.cli import app
from adsb_trust.ingest.beast import convert
from adsb_trust.wire.beast import BeastReader


def test_captures_decode_with_parked_aircraft_at_their_gates() -> None:
    cfg = replace(scenario("airport", gates=3), seconds=60.0)
    r = simulate(cfg)
    obs = convert([r.captures["A1"]], surface_ref=cfg.reference[:2]).observations
    # pyModeS does not judge DF11 parity (it can carry an interrogator code)
    assert all(o.crc_ok for o in obs if o.df == 17)
    for k, (lat, lon) in enumerate(cfg.gates):
        got = [o for o in obs if o.icao == f"de01{k:02x}" and o.lat is not None]
        assert got and all(o.on_ground and o.gs_kt == 0.0 for o in got)
        off = LocalFrame(lat, lon, 0.0).enu(got[0].lat, got[0].lon, 0.0)  # type: ignore[arg-type]
        assert np.linalg.norm(off) < 5 * cfg.position_error_m


def test_arrival_times_match_geometry_and_clocks() -> None:
    base = scenario("airport", gates=1)
    ants = (
        SimAntenna("A0", (0.0, 0.0, 0.0), receive_prob=1.1),
        SimAntenna("A1", (3000.0, -500.0, 40.0), 100.0, 2.0, receive_prob=1.1),
    )
    cfg = replace(
        base,
        antennas=ants,
        flights=(),
        seconds=50.0,
        timing_noise_s=0.0,
        path_error_s=0.0,
        clock_wander=0.0,
    )
    r = simulate(cfg)
    a, b = (BeastReader().feed(r.captures[n]) for n in ("A0", "A1"))
    assert [f.payload for f in a] == [f.payload for f in b] and len(a) > 50
    gate = LocalFrame(*cfg.reference).enu(*cfg.gates[0], cfg.ground_alt_m)
    path = np.linalg.norm(gate - np.array(ants[1].enu_m)) - np.linalg.norm(gate)
    for fa, fb in zip(a, b, strict=True):
        ta, tb = fa.mlat / CLOCK_HZ, fb.mlat / CLOCK_HZ
        true = (tb - 100.0) / (1 + 2e-6) - ta
        assert true == pytest.approx(path / C_M_S, abs=1.1 / CLOCK_HZ)


def test_shared_clock_has_one_rate_and_wander() -> None:
    cfg = replace(
        scenario("airport", gates=1),
        flights=(),
        seconds=100.0,
        timing_noise_s=0.0,
        path_error_s=0.0,
        shared_clock=True,
        clock_wander=1e-7,
    )
    cfg = replace(cfg, antennas=tuple(replace(a, receive_prob=1.1) for a in cfg.antennas))
    r = simulate(cfg)
    a, b = (BeastReader().feed(r.captures[n]) for n in ("A0", "A2"))
    d = np.array([y.mlat - x.mlat for x, y in zip(a, b, strict=True)])
    assert np.ptp(d) <= 3  # rounding to ticks only


def test_same_seed_same_bytes(tmp_path: Path) -> None:
    cfg = replace(scenario("downtown", gates=4, seed=7), seconds=20.0)
    for d in ("a", "b"):
        write_sim(cfg, tmp_path / d)
    names = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert names == ["A0.beast", "A1.beast", "A2.beast", "A3.beast", "calibration.toml"] + [
        "truth.json"
    ]
    for n in names:
        assert (tmp_path / "a" / n).read_bytes() == (tmp_path / "b" / n).read_bytes()
    other = simulate(replace(cfg, seed=8))
    assert other.captures["A0"] != (tmp_path / "a/A0.beast").read_bytes()


def test_cli_config_does_not_leak_the_answer(tmp_path: Path) -> None:
    args = ["calib", "sim", str(tmp_path / "s"), "--seconds", "10", "--gates", "2"]
    res = CliRunner().invoke(app, args)
    assert res.exit_code == 0, res.output
    cfg = tomllib.loads((tmp_path / "s/calibration.toml").read_text())
    assert [set(a) for a in cfg["antenna"]] == [{"name", "capture", "alt_m", "alt_sigma_m"}] * 3
    assert json.loads((tmp_path / "s/truth.json").read_text())["synthetic"] is True


def test_bad_scenarios() -> None:
    assert CliRunner().invoke(app, ["calib", "sim", "x", "--scenario", "moon"]).exit_code == 2
    cfg = scenario("airport")
    with pytest.raises(ValueError, match="reference"):
        simulate(replace(cfg, antennas=cfg.antennas[1:]))


def test_long_captures_stay_valid() -> None:
    cfg = replace(scenario("airport", gates=1), seconds=3600.0)
    assert simulate(cfg).truth["messages_sent"] > 80_000  # type: ignore[operator]
