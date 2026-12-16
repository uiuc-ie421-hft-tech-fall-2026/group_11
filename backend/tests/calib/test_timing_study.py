from __future__ import annotations

import json
import socket
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from calib.helpers import beast
from typer.testing import CliRunner

from adsb_trust.calib.study import CASES, run_case
from adsb_trust.calib.timing import TimingResult, timing_errors
from adsb_trust.cli import app
from adsb_trust.iq.synth import SynthConfig, write_synth
from adsb_trust.iq.traffic import identification
from adsb_trust.wire.beast import BeastFrame, BeastReader

RUN = CliRunner()


def truth_file(folder: Path, rows: list[tuple[float, str]]) -> Path:
    path = folder / "truth.jsonl"
    path.write_text("".join(json.dumps({"t": t, "hex": h}) + "\n" for t, h in rows))
    return path


def test_timing_errors_and_cli(tmp_path: Path) -> None:
    rows = [(0.01 * k, identification(0xDE0100, f"T{k % 3}")) for k in range(30)]
    truth = truth_file(tmp_path, rows)
    late = [(t + 200e-6 + (-1) ** k * 1e-6, h) for k, (t, h) in enumerate(rows)]
    data = beast(late[:-5])
    r = timing_errors(truth, BeastReader().feed(data))
    assert r.sent == 30 and len(r.errors_s) == 25
    assert r.delay_s == pytest.approx(200e-6, abs=1.1e-6)
    assert r.scatter_s == pytest.approx(1e-6, rel=0.1)
    (tmp_path / "c.beast").write_bytes(data)
    res = RUN.invoke(app, ["calib", "timing", str(tmp_path), str(tmp_path / "c.beast")])
    assert res.exit_code == 0 and "25 of 30" in res.output
    (tmp_path / "e.beast").write_bytes(b"")
    res = RUN.invoke(app, ["calib", "timing", str(tmp_path), str(tmp_path / "e.beast")])
    assert res.exit_code == 2


def _readsb(readsb: str, samples: bytes) -> list[BeastFrame]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    argv = [readsb, "--device-type", "ifile", "--ifile", "-", "--iformat", "SC16Q11", "--quiet"]
    argv += ["--net", "--net-bind-address", "127.0.0.1", "--net-bo-port", str(port)]
    proc = subprocess.Popen(
        argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        for _ in range(100):
            try:
                conn = socket.create_connection(("127.0.0.1", port))
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError("readsb did not open its Beast port")
        frames: list[BeastFrame] = []

        def collect() -> None:
            reader = BeastReader()
            while data := conn.recv(65536):
                frames.extend(reader.feed(data))

        with conn:
            t = threading.Thread(target=collect, daemon=True)
            t.start()
            time.sleep(0.3)  # let readsb register the client before the first message
            assert proc.stdin is not None
            proc.stdin.write(samples)
            proc.stdin.close()
            proc.wait(30)
            t.join(10)
        return frames
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.slow
def test_readsb_timing_matches_the_documented_numbers(tmp_path: Path) -> None:
    """docs/calibration.md: tens of ns of scatter, and weak signals stamped later."""
    import shutil

    readsb = shutil.which("readsb")
    if readsb is None:
        pytest.skip("not on PATH: readsb (scripts/build-decoders.sh)")
    results: list[TimingResult] = []
    for amplitude in (0.3, 0.05):
        rec = tmp_path / str(amplitude)
        write_synth(SynthConfig(seconds=3.0, seed=1, lead_in_s=0.5, amplitude=amplitude), rec)
        frames = _readsb(readsb, (rec / "samples.sc16q11").read_bytes())
        results.append(timing_errors(rec / "truth.jsonl", frames))
    strong, weak = results
    assert len(strong.errors_s) > 0.95 * strong.sent
    assert strong.scatter_s < 35e-9 and weak.scatter_s < 70e-9
    assert 40e-9 < np.mean(weak.errors_s) - np.mean(strong.errors_s) < 200e-9


def test_study_base_case_error_bars_are_honest() -> None:
    name = next(iter(CASES))
    r = run_case(name, CASES[name], range(3))
    assert r.failed == 0 and r.solved == 9
    assert r.within_2_sigma > 0.8 and r.median_m < 150


def test_study_cli() -> None:
    res = RUN.invoke(app, ["calib", "study", "--runs", "1", "--only", "one roof"])
    assert res.exit_code == 0 and "| 3/3 |" in res.output, res.output
    assert RUN.invoke(app, ["calib", "study", "--only", "nonsense"]).exit_code == 2
