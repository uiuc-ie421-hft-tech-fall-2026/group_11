"""End-to-end: synthetic IQ -> real decoders -> Beast out, checked against the answer key.

Needs readsb (and dump1090-fa, mbuffer for some tests) on PATH; CI builds them with
scripts/build-decoders.sh. Skipped locally when missing.
"""

from __future__ import annotations

import json
import socket
import threading
from pathlib import Path

import pytest
from conftest import need, write_configs

from adsb_trust.iq.files import resolve
from adsb_trust.pipeline.config import load_pipeline
from adsb_trust.pipeline.run import Pipeline, describe_source, run, wait_for_port
from adsb_trust.wire.beast import BeastReader

pytestmark = pytest.mark.slow


def _collect(port: int) -> tuple[list[bytes], threading.Thread]:
    s = socket.create_connection(("127.0.0.1", port))
    reader, frames = BeastReader(), []

    def loop() -> None:
        with s:
            while data := s.recv(65536):
                frames.extend(f.payload for f in reader.feed(data) if not f.is_heartbeat)

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return frames, t


def _truth(rec: Path) -> list[str]:
    return [json.loads(line)["hex"].lower() for line in (rec / "truth.jsonl").open()]


def _run(cfg_path: Path, name: str = "cap") -> tuple[list[bytes], Pipeline]:
    cfg = load_pipeline(cfg_path)
    pipe = Pipeline(cfg, describe_source(cfg.source), capture_name=name)
    try:
        pipe.start_decoders()
        frames, t = _collect(cfg.output.beast_port)
        pipe.start_source()
        assert pipe.wait_stream_end(60) == 0
        if pipe.plan and pipe.plan.merger:
            t.join(2)  # merger keeps serving; give it time to forward the last frames
        else:
            t.join(10)
    finally:
        pipe.stop()
    pipe.write_capture_manifest()
    return frames, pipe


def test_readsb_with_capture(tmp_path: Path, synth_rec: Path) -> None:
    need("readsb", "mbuffer")
    frames, pipe = _run(write_configs(tmp_path, synth_rec, decoders=["readsb"]))
    truth = _truth(synth_rec)
    assert sorted(f.hex() for f in frames) == sorted(truth)
    cap = tmp_path / "caps" / "cap"
    m = json.loads((cap / "manifest.json").read_text())
    assert m["origin"]["kind"] == "captured" and m["synthetic"] is True
    # The saved IQ is byte-identical to what went in, so it replays to the same frames.
    src = resolve(synth_rec)
    assert (cap / m["data_file"]).read_bytes() == src.path.read_bytes()
    assert m["sha256"] == json.loads((synth_rec / "manifest.json").read_text())["sha256"]


def test_dump1090_no_capture(tmp_path: Path, synth_rec: Path) -> None:
    need("dump1090-fa")
    frames, pipe = _run(write_configs(tmp_path, synth_rec, decoders=["dump1090-fa"], split=False))
    truth = set(_truth(synth_rec))
    assert frames and {f.hex() for f in frames} <= truth
    assert pipe.write_capture_manifest() is None


def test_two_decoders_merged_with_types(tmp_path: Path, synth_rec: Path) -> None:
    need("readsb", "dump1090-fa", "mbuffer")
    cfg = write_configs(
        tmp_path, synth_rec, decoders=["readsb", "dump1090-fa"], speed=1, json_dir=True, db=True
    )
    frames, _ = _run(cfg)
    truth = _truth(synth_rec)
    # Both decoders' messages arrive: readsb alone already decodes every burst.
    assert len(frames) > len(truth) and set(f.hex() for f in frames) == set(truth)
    aircraft = json.loads((tmp_path / "json" / "aircraft.json").read_text())["aircraft"]
    types = {a["hex"]: a.get("t") for a in aircraft}
    assert types["4840d6"] == "F70" and types["40621d"] == "B77W"  # from the database file
    assert (tmp_path / "caps" / "cap" / "manifest.json").exists()


def test_run_helper(tmp_path: Path, synth_rec: Path) -> None:
    need("readsb")
    cfg = load_pipeline(write_configs(tmp_path, synth_rec, decoders=["readsb"], split=False))
    seen: list[bool] = []
    rc = run(cfg, describe_source(cfg.source), capture_name="x", on_ready=lambda: seen.append(1))
    assert rc == 0 and seen


def test_wait_for_port_timeout() -> None:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(TimeoutError):
        wait_for_port("127.0.0.1", port, timeout_s=0.2)


def test_stalled_disk_does_not_stall_decoder(tmp_path: Path) -> None:
    """SPLIT-01: while the disk takes nothing, the decoder side still gets every byte at once
    (up to the recorder's buffer). Uses the exact split and recorder commands of the plan."""
    import os
    import subprocess
    import time

    from adsb_trust.pipeline.commands import build_plan
    from adsb_trust.pipeline.config import PipelineConfig, SplitConfig

    need("mbuffer")
    cfg = PipelineConfig(Path("s"), split=SplitConfig(True, tmp_path, buffer="32M"))
    plan = build_plan(cfg, "sc16q11", run_dir=tmp_path, capture_name="c")
    assert plan.split and plan.recorder and plan.capture
    plan.capture.parent.mkdir()
    os.mkfifo(plan.capture)  # a "disk" that accepts the open but reads nothing for now
    disk = os.open(plan.capture, os.O_RDWR)
    os.mkfifo(plan.fifos[0])
    hold = os.open(plan.fifos[0], os.O_RDWR)
    data = os.urandom(8 << 20)  # 8 MB: far more than a pipe holds (64 KB)
    quiet = subprocess.DEVNULL
    rec = subprocess.Popen(plan.recorder, stdout=quiet, stderr=quiet)
    t0 = time.monotonic()
    split = subprocess.Popen(
        plan.split, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=quiet
    )
    assert split.stdin is not None and split.stdout is not None
    stdin = split.stdin

    def feed() -> None:
        stdin.write(data)
        stdin.close()

    threading.Thread(target=feed, daemon=True).start()
    got = bytearray()
    while len(got) < len(data):
        chunk = split.stdout.read(1 << 16)
        assert chunk, "decoder side ended early"
        got += chunk
    elapsed = time.monotonic() - t0
    split.wait(10)
    os.close(hold)
    drained = bytearray()  # now the "disk" catches up and gets everything
    while len(drained) < len(data):
        drained += os.read(disk, 1 << 20)
    rec.wait(10)
    os.close(disk)
    assert bytes(got) == data and bytes(drained) == data
    assert elapsed < 5


def test_traffic_positions_reach_aircraft_json(tmp_path: Path) -> None:
    """Synthetic moving aircraft -> readsb -> aircraft.json at the true positions (VIZ-03)."""
    from adsb_trust.iq.synth import SynthConfig, write_synth
    from adsb_trust.iq.traffic import DEMO_FLEET

    need("readsb")
    rec = tmp_path / "traffic"
    write_synth(SynthConfig(seconds=4.0, traffic=DEMO_FLEET, lead_in_s=0.3, seed=7), rec)
    cfg = load_pipeline(
        write_configs(tmp_path, rec, decoders=["readsb"], speed=1, split=False, json_dir=True)
    )
    assert run(cfg, describe_source(cfg.source), capture_name="x") == 0
    aircraft = json.loads((tmp_path / "json" / "aircraft.json").read_text())["aircraft"]
    by_hex = {a["hex"]: a for a in aircraft}
    assert set(by_hex) == {f"{f.icao:06x}" for f in DEMO_FLEET}
    truth = [json.loads(line) for line in (rec / "truth.jsonl").open()]
    for f in DEMO_FLEET:
        a = by_hex[f"{f.icao:06x}"]
        sent = [t for t in truth if t["icao"] == a["hex"] and t["kind"] == "position"]
        assert a["flight"].strip() == f.callsign
        # aircraft.json is written once a second, so it holds one of the recent positions;
        # it must be one that was sent, to within the CPR grid (about 5 m)
        assert any(
            abs(a["lat"] - t["lat"]) < 1e-4 and abs(a["lon"] - t["lon"]) < 1e-4 for t in sent[-4:]
        )
        assert abs(a["gs"] - f.gs_kt) <= 1 and abs(a["track"] - f.track_deg) < 0.5


def test_kill_also_stops_the_decoder(tmp_path: Path, synth_rec: Path) -> None:
    import signal
    import subprocess
    import sys

    need("readsb")
    path = write_configs(tmp_path, synth_rec, decoders=["readsb"], speed=0.01, split=False)
    port = load_pipeline(path).output.beast_port
    argv = [sys.executable, "-m", "adsb_trust", "pipeline", "up", str(path)]
    with subprocess.Popen(argv, stderr=subprocess.DEVNULL) as p:
        wait_for_port("127.0.0.1", port)
        p.send_signal(signal.SIGTERM)
        p.wait(15)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
