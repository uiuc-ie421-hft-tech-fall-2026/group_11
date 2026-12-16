import json
from pathlib import Path

import numpy as np
import pytest
from helpers import need_readsb
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift import decode
from adsb_trust.drift.config import AddedDrift, DriftConfigError, load_config
from adsb_trust.drift.decode import Decoder, DecoderError
from adsb_trust.drift.measure import (
    CHUNK,
    HISTORY,
    MeasureStats,
    _Recent,
    add_drift,
    address_of,
    compare,
    messages,
)
from adsb_trust.drift.simulate import NO_DRIFT, SimConfig, schedule, write_sim
from adsb_trust.iq.synth import burst_envelope
from adsb_trust.iq.traffic import acquisition_squitter, airborne_velocity


def burst(shift_ns: float = 0.0) -> np.ndarray:
    _, env = burst_envelope(airborne_velocity(0xDE0001, 100, 90, 0), 1e-5 + shift_ns * 1e-9, 2.4e6)
    z = np.zeros(320, np.complex64)
    z[24 : 24 + len(env)] = env[:296]
    return z


@pytest.mark.parametrize("shift_ns", [-700.0, -150.0, 0.0, 40.0, 250.0])
def test_compare_finds_phase_gain_and_time(shift_ns: float) -> None:
    y = add_drift(burst(), AddedDrift(50.0, -3.0, shift_ns), 60.0)
    d = compare(burst(), y)
    assert d is not None
    assert d.phase_deg == pytest.approx(50.0, abs=0.5)
    assert d.time_ns == pytest.approx(shift_ns, abs=2.0)
    assert d.gain_db == pytest.approx(-3.0, abs=0.05)
    assert d.coherence == pytest.approx(1.0, abs=0.01)


def test_compare_without_signal() -> None:
    assert compare(burst(), np.zeros(320, np.complex64)) is None
    rng = np.random.default_rng(0)
    noise = (rng.normal(size=320) + 1j * rng.normal(size=320)).astype(np.complex64)
    d = compare(burst(), noise)
    assert d is not None and d.coherence < 0.3


def test_address_of() -> None:
    good = bytes.fromhex(acquisition_squitter(0xDE0001))
    assert address_of(good) == "de0001"
    assert address_of(good[:-1] + bytes([good[-1] ^ 0x05])) == "de0001"  # interrogator code
    assert address_of(good[:-2] + bytes([good[-2] ^ 1, good[-1]])) is None
    assert address_of(bytes([0x20]) + good[1:]) is None


def test_known_drift_is_measured(tmp_path: Path) -> None:
    """Put a known drift in, get it back, to within a fifth of what would raise an alert."""
    need_readsb()
    sim = SimConfig((NO_DRIFT, AddedDrift(60.0, 3.0, 150.0)), planes=2, seconds=20.0)
    write_sim(sim, tmp_path)
    cfg = load_config(tmp_path / "drift.toml")
    stats = MeasureStats()
    got = list(messages(cfg, stats))
    assert len(got) >= 0.95 * len(schedule(sim)) and stats.too_late == 0
    mine = [m for m in got if m.icao == "de0100"]
    t = np.array([m.t for m in mine])
    limit = cfg.settings
    for name, after_20s, alert in (
        ("phase_deg", 20.0, limit.alert_phase_deg),
        ("gain_db", 1.0, limit.alert_gain_db),
        ("time_ns", 50.0, limit.alert_time_ns),
    ):
        v = np.array([getattr(m.differences["rx2"], name) for m in mine])
        v = np.unwrap(v, period=360) if name == "phase_deg" else v
        assert np.polyfit(t, v, 1)[0] * 20 == pytest.approx(after_20s, abs=alert / 5)


def test_measure_cli_is_repeatable(tmp_path: Path) -> None:
    need_readsb()
    write_sim(SimConfig(seconds=12.0), tmp_path)
    with (tmp_path / "drift.toml").open("a") as f:  # the last stream is rx2
        f.write("[stream.test_drift]\ngain_db_per_min = -60.0\n")
    outs = []
    for name in ("a.jsonl", "b.jsonl"):
        args = ["drift", "measure", str(tmp_path / "drift.toml"), "--out", str(tmp_path / name)]
        res = CliRunner().invoke(app, args)
        assert res.exit_code == 0, res.output
        assert "4 stops; 0 came too late" in res.output
        outs.append((tmp_path / name).read_bytes())
    assert outs[0] == outs[1]
    rows = [json.loads(x) for x in outs[0].splitlines()]
    mine = [r for r in rows if r["stop"] == "de0100/1"]
    assert mine[-1]["gain_db"] - mine[0]["gain_db"] == pytest.approx(-11.5, abs=1.0)


def test_decoder_problems_are_explained(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(DriftConfigError, match="build-decoders"):
        Decoder("no-such-readsb", "sc16q11", 199.8)
    with pytest.raises(DecoderError, match="did not open"):
        Decoder("true", "sc16q11", 199.8)  # exits at once
    monkeypatch.setattr(decode.time, "sleep", lambda s: None)
    with pytest.raises(DecoderError, match="did not open"):
        Decoder("cat", "sc16q11", 199.8)
    write_sim(SimConfig(seconds=1.0), tmp_path)
    cfg = tmp_path / "drift.toml"
    cfg.write_text(cfg.read_text() + '\n[decoder]\nbinary = "true"\n')
    res = CliRunner().invoke(app, ["drift", "measure", str(cfg), "--out", str(tmp_path / "x")])
    assert res.exit_code == 2 and "error:" in res.output


def test_recent_samples_across_chunks_and_after_they_are_dropped() -> None:
    r = _Recent(["sc16q11"])
    for k in range(HISTORY + 1):
        r.add([np.full(2 * CHUNK, k, "<i2").tobytes()])
    cut = r.cut(0, 2 * CHUNK - 3, 5)
    assert cut is not None
    assert (cut.real * 2048).tolist() == [1, 1, 1, 2, 2]
    assert r.cut(0, CHUNK - 3, 5) is None  # chunk 0 is gone
    assert r.cut(0, (HISTORY + 1) * CHUNK - 3, 5) is None  # not there yet
