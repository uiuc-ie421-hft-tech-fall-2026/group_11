import json
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift.config import AddedDrift, load_config
from adsb_trust.drift.simulate import NO_DRIFT, SimConfig, radio_burst, schedule, write_sim
from adsb_trust.iq.files import resolve
from adsb_trust.iq.formats import to_complex


def test_known_drift_is_in_the_samples(tmp_path: Path) -> None:
    drift = AddedDrift(phase_deg_per_min=600.0, gain_db_per_min=30.0)
    cfg = SimConfig((NO_DRIFT, drift), planes=1, seconds=3.0, noise_rms=1e-6, fmt="sc16q11")
    folders = write_sim(cfg, tmp_path)
    x, y = (to_complex(resolve(f).path.read_bytes(), "sc16q11") for f in folders)
    bursts = schedule(cfg)
    ratio = []
    for b in bursts:
        i = round(b.t * 2.4e6)
        ratio.append(
            np.vdot(x[i : i + 150], y[i : i + 150]) / np.vdot(x[i : i + 150], x[i : i + 150])
        )
    t = np.array([b.t for b in bursts])
    assert np.polyfit(t, np.unwrap(np.angle(ratio, deg=True), period=360), 1)[0] == pytest.approx(
        10.0, abs=0.2
    )
    assert np.polyfit(t, 20 * np.log10(np.abs(ratio)), 1)[0] == pytest.approx(0.5, abs=0.02)


def test_sim_cli_is_repeatable_and_loadable(tmp_path: Path) -> None:
    for d in ("a", "b"):
        args = ["drift", "sim", str(tmp_path / d), "--seconds", "1", "--antennas", "3"]
        res = CliRunner().invoke(app, args)
        assert res.exit_code == 0, res.output
    for f in ("rx3/samples.uc8", "truth.json", "drift.toml"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()
    cfg = load_config(tmp_path / "a/drift.toml")
    assert [s.name for s in cfg.others] == ["rx2", "rx3"]
    assert json.loads((tmp_path / "a/truth.json").read_text())["synthetic"] is True


def test_a_small_shift_does_not_change_a_burst() -> None:
    frame = schedule(SimConfig())[0].hex
    energy = []
    for shift in np.linspace(0, 1 / 2.4e6, 7):
        _, z = radio_burst(frame, 1e-3 + shift, 2.4e6)
        energy.append(float(np.sum(np.abs(z) ** 2)))
    assert max(energy) / min(energy) == pytest.approx(1.0, abs=0.002)
