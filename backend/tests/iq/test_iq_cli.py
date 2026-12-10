import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.iq import cli as iq_cli

runner = CliRunner()


def test_synth_inspect_convert_replay(tmp_path: Path) -> None:
    out = tmp_path / "s"
    r = runner.invoke(app, ["iq", "synth", str(out), "--seconds", "0.1", "--seed", "4"])
    assert r.exit_code == 0, r.output
    r = runner.invoke(app, ["iq", "inspect", str(out), "--max-seconds", "0.05"])
    d = json.loads(r.output)
    assert d["format"] == "sc16q11" and "SC16Q11" in d["decoder_input"]
    r = runner.invoke(app, ["iq", "convert", str(out), str(tmp_path / "c"), "--to", "cf32"])
    assert r.exit_code == 0, r.output
    m = json.loads((tmp_path / "c" / "manifest.json").read_text())
    assert m["origin"]["kind"] == "converted" and m["synthetic"] and m["format"] == "cf32"
    assert (tmp_path / "c" / "truth.jsonl").exists()
    d = json.loads(runner.invoke(app, ["iq", "inspect", str(tmp_path / "c")]).output)
    assert "convert first" in d["decoder_input"]
    r = runner.invoke(
        app, ["iq", "convert", str(tmp_path / "c"), str(tmp_path / "g"), "--gain", "100"]
    )
    assert (
        "clipped" in r.output
        and json.loads((tmp_path / "g/manifest.json").read_text())["clipped_values"] > 0
    )
    dst = tmp_path / "replayed.sc16q11"
    r = runner.invoke(app, ["iq", "replay", str(out), "--speed", "0", "--out", str(dst)])
    assert r.exit_code == 0 and dst.read_bytes() == (out / "samples.sc16q11").read_bytes()
    r = runner.invoke(app, ["iq", "replay", str(out), "--speed", "0"])
    assert r.stdout_bytes.startswith(dst.read_bytes()[:64])


def test_errors(tmp_path: Path) -> None:
    f = tmp_path / "x.bin"
    f.write_bytes(b"\x00" * 8)
    assert runner.invoke(app, ["iq", "inspect", str(f)]).exit_code == 2
    r = runner.invoke(app, ["iq", "synth", str(tmp_path / "s"), "--frame", "8D00"])
    assert r.exit_code == 2
    assert runner.invoke(app, ["iq", "read", "nohostport"]).exit_code == 2
    bad = tmp_path / "bad.toml"
    bad.write_text('[source]\nkind="x"\n')
    assert runner.invoke(app, ["iq", "source", str(bad)]).exit_code == 2


def test_source_dry_run_and_file_source(tmp_path: Path, repo: Path) -> None:
    runner.invoke(app, ["iq", "synth", str(tmp_path / "iq"), "--seconds", "0.05"])
    cfg = tmp_path / "c.toml"
    cfg.write_text('[source]\nkind="file"\n[file]\npath="iq"\nspeed=0\n')
    r = runner.invoke(app, ["iq", "source", str(cfg), "--dry-run"])
    assert "replay" in r.output and "--iformat SC16Q11" in r.output
    r = runner.invoke(app, ["iq", "source", str(cfg), "--out", str(tmp_path / "o")])
    assert (tmp_path / "o").read_bytes() == (tmp_path / "iq/samples.sc16q11").read_bytes()
    cfg.write_text('[source]\nkind="tcp"\n[tcp]\nport=1\n')
    assert (
        "read tcp 127.0.0.1:1" in runner.invoke(app, ["iq", "source", str(cfg), "--dry-run"]).output
    )
    cfg.write_text('[source]\nkind="pluto"\n')
    r = runner.invoke(app, ["iq", "source", str(cfg), "--dry-run"])
    assert "iio_readdev -u ip:pluto.local" in r.output


def test_serve_and_read_commands(tmp_path: Path) -> None:
    runner.invoke(app, ["iq", "synth", str(tmp_path / "iq"), "--seconds", "0.05"])
    port = 31977
    t = threading.Thread(
        target=iq_cli.serve_cmd,
        kwargs=dict(path=tmp_path / "iq", fmt=None, rate=None, host="127.0.0.1", port=port,
                    speed=0, loop=False, wait_for_client=True),
    )  # fmt: skip
    t.start()
    out = tmp_path / "got"
    for _ in range(50):
        try:
            iq_cli.read_cmd(f"127.0.0.1:{port}", fmt="sc16q11", out=str(out), reconnect=False)
            break
        except OSError:
            time.sleep(0.05)
    t.join(10)
    assert out.read_bytes() == (tmp_path / "iq/samples.sc16q11").read_bytes()
    cfg = tmp_path / "c.toml"
    cfg.write_text(f'[source]\nkind="tcp"\n[tcp]\nport={port}\nreconnect=false\n')
    t = threading.Thread(
        target=iq_cli.serve_cmd,
        kwargs=dict(path=tmp_path / "iq", fmt=None, rate=None, host="127.0.0.1", port=port,
                    speed=0, loop=False, wait_for_client=True),
    )  # fmt: skip
    t.start()
    time.sleep(0.3)
    r = runner.invoke(app, ["iq", "source", str(cfg), "--out", str(tmp_path / "got2")])
    t.join(10)
    assert r.exit_code == 0 and (tmp_path / "got2").read_bytes() == out.read_bytes()


@pytest.mark.skipif(
    shutil.which("readsb") is None, reason="readsb not installed (Phase 3 builds it)"
)
def test_readsb_decodes_every_synthetic_burst(tmp_path: Path) -> None:
    runner.invoke(app, ["iq", "synth", str(tmp_path / "iq"), "--seconds", "1", "--seed", "9"])
    out = subprocess.run(
        ["readsb", "--device-type", "ifile", "--ifile", str(tmp_path / "iq/samples.sc16q11"),
         "--iformat", "SC16Q11", "--raw"],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    got = sorted(line.strip("*;").upper() for line in out.stdout.split())
    truth = sorted(json.loads(x)["hex"] for x in (tmp_path / "iq/truth.jsonl").read_text().split())
    assert got == truth
