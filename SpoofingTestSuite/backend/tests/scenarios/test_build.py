import json
from pathlib import Path

from _support import TESTTXT_REC
from conftest import write_suite
from typer.testing import CliRunner

from spoof_suite.cli import app
from spoof_suite.injector.engine import read_scenario
from spoof_suite.labels.io import read_answer_key
from spoof_suite.scenarios.build import SUITE_FILE, build_suite, scenario_dirs


def test_tiny_suite_index(tiny_suite: Path) -> None:
    index = json.loads((tiny_suite / SUITE_FILE).read_text())
    names = [s["name"] for s in index["scenarios"]]
    assert names == [
        "dev-a-ghost-T2-s1",
        "dev-a-ghost-T2-s2",
        "dev-a-dup-icao-30km-T2-s1",
        "dev-a-dup-icao-30km-T2-s2",
        "test-a-ghost-T2-s100",
        "dev-c-clean-s0",
        "dev-ev-hard_negative-s0",
    ]
    kinds = {s["name"]: s["kind"] for s in index["scenarios"]}
    assert kinds["dev-c-clean-s0"] == "clean"
    assert kinds["dev-ev-hard_negative-s0"] == "hard_negative"
    assert index["skipped"] == []
    test = read_scenario(tiny_suite / "test-a-ghost-T2-s100")
    assert test.split == "test"
    _, truth = read_answer_key(tiny_suite / "test-a-ghost-T2-s100")
    assert all(a.rf_model == "attacker_site" for a in truth.attacks)
    assert {b["split"] for b in index["bases"]} == {"dev", "test"}


def test_rebuild_uses_cache_and_is_identical(tmp_path: Path) -> None:
    cfg = write_suite(tmp_path)
    out = tmp_path / "out"
    first = build_suite(cfg, out)
    before = (out / SUITE_FILE).read_bytes()
    second = build_suite(cfg, out)
    assert first.built == 5 and second.built == 0 and second.cached == 5
    assert (out / SUITE_FILE).read_bytes() == before
    other = tmp_path / "other"
    build_suite(cfg, other)
    for s, d in scenario_dirs(out):
        assert (d / "obs.jsonl").read_bytes() == (other / s["name"] / "obs.jsonl").read_bytes()


def test_unsupported_attack_is_skipped_with_reason(tmp_path: Path) -> None:
    cfg = write_suite(tmp_path, recording=TESTTXT_REC)
    r = build_suite(cfg, tmp_path / "out")
    skipped = {s["name"]: s["reason"] for s in r.index["skipped"]}
    assert list(skipped) == ["rec-dup-icao-30km-T2-s7"]
    assert "dup_icao" in skipped["rec-dup-icao-30km-T2-s7"]
    assert "rec-ghost-T2-s7" in [s["name"] for s in r.index["scenarios"]]


def test_cli_build_and_list(tmp_path: Path, tiny_suite: Path) -> None:
    runner = CliRunner()
    res = runner.invoke(app, ["suite", "list", str(tiny_suite)])
    assert res.exit_code == 0, res.output
    assert "test  attack" in res.output and "dev-c-clean-s0" in res.output
    bad = tmp_path / "bad.toml"
    bad.write_text('name = "x"\nbases = [{id = "a", split = "dev"}]\ngroups = []\n')
    res = runner.invoke(app, ["suite", "build", str(bad), "--out", str(tmp_path / "o")])
    assert res.exit_code == 1


def test_cli_build_reports_skips(tmp_path: Path) -> None:
    cfg = write_suite(tmp_path, recording=TESTTXT_REC)
    res = CliRunner().invoke(app, ["suite", "build", str(cfg), "--out", str(tmp_path / "o")])
    assert res.exit_code == 0, res.output
    assert "1 skipped" in res.output and "skipped rec-dup-icao" in res.output
