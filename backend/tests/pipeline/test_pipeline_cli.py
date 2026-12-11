from __future__ import annotations

from pathlib import Path

import pytest
from conftest import need, write_configs
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.pipeline import run as run_mod
from adsb_trust.pipeline.commands import build_plan
from adsb_trust.pipeline.config import PipelineConfig
from adsb_trust.pipeline.run import describe_source, missing_binaries

runner = CliRunner()


def _src(tmp: Path, body: str) -> Path:
    p = tmp / "src.toml"
    p.write_text(body)
    return p


def test_describe_tcp_pluto_and_rate(tmp_path: Path, synth_rec: Path) -> None:
    info = describe_source(_src(tmp_path, '[source]\nkind = "tcp"\n[tcp]\nport = 1\n'))
    assert (info.fmt, info.rate_hz, info.center_freq_hz) == ("sc16q11", 2.4e6, None)
    info = describe_source(_src(tmp_path, '[source]\nkind = "pluto"\n'))
    assert info.center_freq_hz == 1.09e9 and info.description.startswith("pluto")
    info = describe_source(_src(tmp_path, f'[source]\nkind = "file"\n[file]\npath = "{synth_rec}"'))
    assert info.synthetic and info.fmt == "sc16q11"
    with pytest.raises(ValueError, match="2.4 MS/s"):
        describe_source(_src(tmp_path, '[source]\nkind = "tcp"\n[tcp]\nport = 1\nrate = 2e6\n'))


def test_missing_binaries(tmp_path: Path) -> None:
    from adsb_trust.pipeline.config import DecoderConfig, SplitConfig

    cfg = PipelineConfig(
        Path("s"),
        decoders=(DecoderConfig("readsb", "no-such-decoder-xyz"),),
        split=SplitConfig(True, tmp_path, binary="no-such-mbuffer-xyz"),
    )
    plan = build_plan(cfg, "sc16q11", run_dir=tmp_path)
    assert missing_binaries(plan) == ["no-such-decoder-xyz", "no-such-mbuffer-xyz"]


def test_plan_command(tmp_path: Path, synth_rec: Path) -> None:
    cfg = write_configs(tmp_path, synth_rec, decoders=["readsb"])
    r = runner.invoke(app, ["pipeline", "plan", str(cfg), "--name", "n1"])
    assert r.exit_code == 0, r.output
    assert "# source: file samples.sc16q11" in r.output
    assert str(tmp_path / "caps" / "n1" / "samples.sc16q11") in r.output


def test_plan_errors_and_missing_db(tmp_path: Path, synth_rec: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[iq]\n")
    r = runner.invoke(app, ["pipeline", "plan", str(bad)])
    assert r.exit_code == 2 and "source is required" in r.output
    cfg = write_configs(tmp_path, synth_rec, decoders=["readsb"])
    cfg.write_text(cfg.read_text().replace("[split]", 'db_file = "nope.csv.gz"\n[split]'))
    r = runner.invoke(app, ["pipeline", "plan", str(cfg)])
    assert "not found, running without aircraft types" in r.output
    assert "--db-file" not in r.output and "capture-" in r.output


def test_up_missing_binary(tmp_path: Path, synth_rec: Path) -> None:
    cfg = write_configs(tmp_path, synth_rec, decoders=["readsb"])
    cfg.write_text(cfg.read_text().replace('kind = "readsb"', 'binary = "no-such-xyz"'))
    r = runner.invoke(app, ["pipeline", "up", str(cfg)])
    assert r.exit_code == 2 and "no-such-xyz" in r.output


def test_up_runs(tmp_path: Path, synth_rec: Path) -> None:
    need("readsb", "mbuffer")
    cfg = write_configs(tmp_path, synth_rec, decoders=["readsb"])
    r = runner.invoke(app, ["pipeline", "up", str(cfg), "--name", "u1"])
    assert r.exit_code == 0, r.output
    assert "ready: Beast" in r.output and "raw IQ saved" in r.output
    assert (tmp_path / "caps" / "u1" / "manifest.json").exists()


def test_run_interrupted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[str] = []

    class Fake:
        def __init__(self, *a: object, **k: object) -> None:
            pass

        def start_decoders(self) -> None:
            raise KeyboardInterrupt

        def stop(self) -> None:
            calls.append("stop")

        def write_capture_manifest(self) -> None:
            calls.append("manifest")

    monkeypatch.setattr(run_mod, "Pipeline", Fake)
    info = run_mod.SourceInfo("sc16q11", 2.4e6, None, False, "x")
    assert run_mod.run(PipelineConfig(Path("s")), info, capture_name="c") == 130
    assert calls == ["stop", "manifest"]
