import json
from pathlib import Path

from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.config import load_receiver_config
from adsb_trust.ingest.common import as_float, as_int
from adsb_trust.recording.jsonl import read_jsonl

runner = CliRunner()


def test_schema_check_and_export(tmp_path: Path, repo: Path) -> None:
    assert runner.invoke(app, ["schema", "check"]).exit_code == 0
    assert runner.invoke(app, ["schema", "check", "--out", str(tmp_path)]).exit_code == 1
    assert runner.invoke(app, ["schema", "export", "--out", str(tmp_path)]).exit_code == 0
    assert runner.invoke(app, ["schema", "check", "--out", str(tmp_path)]).exit_code == 0


def test_beast_t0_makes_time_absolute(repo: Path, tmp_path: Path) -> None:
    src = repo / "fixtures/captures/sample.beast"
    r = runner.invoke(app, ["convert", "beast", str(src), "--out", str(tmp_path), "--t0", "1e9"])
    assert r.exit_code == 0, r.output
    m = json.loads((tmp_path / "manifest.json").read_text())
    assert m["time"]["kind"] == "absolute" and m["t_min"] == 1e9


def test_fixed_snapshot_interval(repo: Path, tmp_path: Path) -> None:
    src = repo / "group_10_project-main/cesium_app/src/test.txt"
    args = ["convert", "hesperus-json", str(src), "--out", str(tmp_path)]
    r = runner.invoke(app, [*args, "--snapshot-interval", "1.0", "--gzip"])
    assert r.exit_code == 0, r.output
    m = json.loads((tmp_path / "manifest.json").read_text())
    assert m["time"]["method"].startswith("snapshot_interval_given")
    rows = list(read_jsonl(tmp_path / "obs.jsonl.gz"))
    assert len(rows) == m["counts"]["observations"]


def test_missing_receiver_config_means_unknown(tmp_path: Path) -> None:
    cfg = load_receiver_config(tmp_path / "nope.toml")
    assert cfg.receiver.provenance == "unknown" and cfg.sbs_timezone == "America/Chicago"
    assert load_receiver_config(None).receiver.lat is None


def test_number_coercion() -> None:
    assert as_float("12.5") == 12.5 and as_float("x") is None and as_float(True) is None
    assert as_float(None) is None and as_float([1]) is None and as_int("3.6") == 4
