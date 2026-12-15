import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app

runner = CliRunner()


def run(args: list[str]) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output


def cases(repo: Path) -> list[tuple[str, Path, list[str]]]:
    return [
        ("hesperus-json", repo / "fixtures/hesperus/test.txt", []),
        ("sbs", repo / "fixtures/captures/sample.sbs", ["--synthetic"]),
        ("beast", repo / "fixtures/captures/sample.beast", ["--synthetic"]),
    ]


@pytest.mark.parametrize("idx", [0, 1, 2])
def test_convert_is_byte_identical(repo: Path, tmp_path: Path, idx: int) -> None:
    fmt, src, extra = cases(repo)[idx]
    for d in ("a", "b"):
        run(["convert", fmt, str(src), "--out", str(tmp_path / d), "--name", "x", *extra])
    for f in ("obs.jsonl", "manifest.json"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()


def test_hesperus_manifest_flags_synthetic_time(repo: Path, tmp_path: Path) -> None:
    run(["convert", "hesperus-json", str(cases(repo)[0][1]), "--out", str(tmp_path)])
    m = json.loads((tmp_path / "manifest.json").read_text())
    assert m["time"]["kind"] == "inferred" and m["time"]["synthetic_time"] is True
    assert m["synthetic"] is False
    assert m["receiver"]["provenance"] == "unknown"
    assert m["source"]["format"] == "hesperus-json"
    assert "raw_frames" not in m["capabilities"] and "per_message" not in m["capabilities"]


def test_sbs_and_beast_manifests(repo: Path, tmp_path: Path) -> None:
    _, sbs, _ = cases(repo)[1]
    _, beast, _ = cases(repo)[2]
    run(["convert", "sbs", str(sbs), "--out", str(tmp_path / "s"), "--synthetic", "--tz", "UTC"])
    run(["convert", "beast", str(beast), "--out", str(tmp_path / "b"), "--synthetic", "--gzip"])
    s = json.loads((tmp_path / "s" / "manifest.json").read_text())
    b = json.loads((tmp_path / "b" / "manifest.json").read_text())
    assert s["time"]["kind"] == "absolute" and "UTC" in s["time"]["method"]
    assert "rssi" not in s["capabilities"]
    assert b["time"]["kind"] == "relative" and b["output"]["file"] == "obs.jsonl.gz"
    assert {"raw_frames", "rssi_per_message"} <= set(b["capabilities"])
    assert b["converter"]["pymodes_version"] == "3.7.0"
    assert s["synthetic"] is True and b["synthetic"] is True


def test_committed_fixture_recording_is_current(repo: Path, tmp_path: Path) -> None:
    rec = repo / "fixtures/recordings/hesperus_testtxt"
    run(
        [
            "convert",
            "hesperus-json",
            str(cases(repo)[0][1]),
            "--out",
            str(tmp_path),
            "--name",
            "hesperus_testtxt",
        ]
    )
    assert (tmp_path / "obs.jsonl").read_bytes() == (rec / "obs.jsonl").read_bytes()
    assert (tmp_path / "manifest.json").read_bytes() == (rec / "manifest.json").read_bytes()


def test_receiver_config_is_used(repo: Path, tmp_path: Path) -> None:
    cfg = tmp_path / "r.toml"
    cfg.write_text('[receiver]\nprovenance="configured"\nlat=40.1\nlon=-88.2\n')
    run(
        [
            "convert",
            "sbs",
            str(cases(repo)[1][1]),
            "--out",
            str(tmp_path / "o"),
            "--receiver",
            str(cfg),
        ]
    )
    m = json.loads((tmp_path / "o" / "manifest.json").read_text())
    assert m["receiver"] == {"alt_m": None, "lat": 40.1, "lon": -88.2, "provenance": "configured"}


@pytest.mark.parametrize(
    ("arg", "ref"),
    [("41.98,-87.90", (41.98, -87.90)), ("kord", (41.98, -87.90)), (None, (40.0, -88.0))],
)
def test_beast_surface_ref(
    repo: Path, tmp_path: Path, arg: str | None, ref: tuple[float, float]
) -> None:
    rec = tmp_path / "r.toml"
    rec.write_text('[receiver]\nprovenance = "configured"\nlat = 40.0\nlon = -88.0\n')
    args = ["convert", "beast", str(cases(repo)[2][1]), "--out", str(tmp_path / "o")]
    args += ["--receiver", str(rec)] + (["--surface-ref", arg] if arg else [])
    run(args)
    got = json.loads((tmp_path / "o/manifest.json").read_text())["converter"]["options"]
    lat, lon = (float(x) for x in got["surface_ref"].split(","))
    assert (lat, lon) == pytest.approx(ref, abs=0.02)  # KORD is looked up by pyModeS


@pytest.mark.parametrize("bad", ["1,2,3", "x,y", "95,0", "ZZZZZ"])
def test_beast_bad_surface_ref(repo: Path, tmp_path: Path, bad: str) -> None:
    args = ["convert", "beast", str(cases(repo)[2][1]), "--out", str(tmp_path / "o")]
    assert runner.invoke(app, [*args, "--surface-ref", bad]).exit_code == 2
