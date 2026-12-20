import json
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift.config import AddedDrift, DriftConfigError, load_config
from adsb_trust.drift.measure import compare
from adsb_trust.drift.simulate import (
    NO_DRIFT,
    PERFECT,
    SimClock,
    SimConfig,
    clocks_of,
    schedule,
    write_sim,
)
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


RATE = 2.4e6
QUIET = {"planes": 1, "seconds": 3.0, "noise_rms": 1e-6, "fmt": "sc16q11"}


def two(tmp_path: Path, name: str, clock: SimClock) -> tuple[SimConfig, np.ndarray, np.ndarray]:
    """Two antennas without drift; the second one on ``clock``."""
    cfg = SimConfig((NO_DRIFT, NO_DRIFT), clocks=(PERFECT, clock), **QUIET)  # type: ignore[arg-type]
    a, b = write_sim(cfg, tmp_path / name)
    x, y = (to_complex(resolve(f).path.read_bytes(), "sc16q11") for f in (a, b))
    return cfg, x, y


def test_default_clocks_change_nothing(tmp_path: Path) -> None:
    plain = write_sim(SimConfig(**QUIET), tmp_path / "plain")  # type: ignore[arg-type]
    named = write_sim(SimConfig(clocks=(PERFECT, PERFECT), **QUIET), tmp_path / "named")  # type: ignore[arg-type]
    for p, n in zip(plain, named, strict=True):
        assert resolve(p).path.read_bytes() == resolve(n).path.read_bytes()


def test_second_box_moves_and_stretches_the_bursts(tmp_path: Path) -> None:
    clock = SimClock("box2", start_offset_s=0.0005, rate_ppm=200.0)  # 200 ppm: 0.6 ms after 3 s
    cfg, x, y = two(tmp_path, "boxes", clock)
    errors = []
    for b in schedule(cfg):
        at_x, at_y = b.t * RATE, clock.file_time(b.t) * RATE  # where each burst begins, in samples
        i, j = round(at_x), round(at_y)
        d = compare(x[i : i + 150], y[j : j + 150])
        assert d is not None
        left_ns = ((at_y - j) - (at_x - i)) / RATE * 1e9  # the part of a sample that rounding left
        errors.append(d.time_ns - left_ns)
    # compare() reads a shift of a few hundred ns on a 150-sample cut to within about 6 ns (2% of
    # a sample; the same with a plain cable delay), so a wrong whole or half sample would show
    assert max(abs(e) for e in errors) < 8.0 and abs(float(np.median(errors))) < 3.0
    assert clock.file_time(3.0) - 3.0 == pytest.approx(0.0005 + 3.0 * 200e-6)


def test_oscillator_offset_turns_the_phase_steadily(tmp_path: Path) -> None:
    lo = 0.5  # Hz: half a turn every second, slow enough to follow burst by burst
    cfg, x, y = two(tmp_path, "lo", SimClock("box2", lo_offset_hz=lo))
    bursts = schedule(cfg)
    turn = [compare(x[round(b.t * RATE) :][:150], y[round(b.t * RATE) :][:150]) for b in bursts]
    phase = np.unwrap([d.phase_deg for d in turn if d], period=360)
    t = [b.t for b, d in zip(bursts, turn, strict=True) if d]
    assert np.polyfit(t, phase, 1)[0] == pytest.approx(-360 * lo, abs=2.0)


def test_cable_adds_delay_and_a_fixed_turn(tmp_path: Path) -> None:
    ns = 30.0
    cfg, x0, y0 = two(tmp_path, "short", PERFECT)
    _, x1, y1 = two(tmp_path, "long", SimClock(cable_ns=ns))
    time, phase = [], []
    for b in schedule(cfg):
        i = round(b.t * RATE)
        d0, d1 = (
            compare(x0[i : i + 150], y0[i : i + 150]),
            compare(x1[i : i + 150], y1[i : i + 150]),
        )
        assert d0 is not None and d1 is not None
        time.append(d1.time_ns - d0.time_ns)
        phase.append((d1.phase_deg - d0.phase_deg + 180) % 360 - 180)
    expected = (-360 * 1090e6 * ns * 1e-9 + 180) % 360 - 180
    assert np.median(time) == pytest.approx(ns, abs=3.0)
    assert np.median(phase) == pytest.approx(expected, abs=2.0)


def test_antennas_of_one_box_share_its_clock() -> None:
    with pytest.raises(ValueError, match="must share"):
        clocks_of(SimConfig(clocks=(PERFECT, SimClock(rate_ppm=3.0))))
    with pytest.raises(ValueError, match="2 antennas"):
        clocks_of(SimConfig(clocks=(PERFECT,)))
    # one box, different cables: fine
    assert len(clocks_of(SimConfig(clocks=(PERFECT, SimClock(cable_ns=12.0))))) == 2


def test_sim_cli_puts_a_second_box_in_its_own_sync_group(tmp_path: Path) -> None:
    args = ["drift", "sim", str(tmp_path), "--seconds", "1", "--ppm", "10", "--start-offset", "2"]
    res = CliRunner().invoke(app, args)
    assert res.exit_code == 0, res.output
    assert "last antenna on box2" in res.output
    assert 'sync_group = "box2"' in (tmp_path / "drift.toml").read_text()
    clocks = json.loads((tmp_path / "truth.json").read_text())["config"]["clocks"]
    assert clocks[1] | {"box": "box2"} == clocks[1] and clocks[1]["rate_ppm"] == 10.0
    assert clocks[1]["start_offset_s"] == pytest.approx(0.002)
    cfg = load_config(tmp_path / "drift.toml")  # clock sync is turned on for the second box
    assert cfg.settings.align == "arrival_time"
    assert [s.sync_group for s in cfg.streams] == ["main", "box2"]
    text = (tmp_path / "drift.toml").read_text().replace('align = "arrival_time"', "")
    (tmp_path / "drift.toml").write_text(text)
    with pytest.raises(DriftConfigError, match="do not share a clock"):
        load_config(tmp_path / "drift.toml")  # without it, still refused
