import json
from pathlib import Path

import pytest
from _support import small_config
from typer.testing import CliRunner

from adsb_trust.recording.writer import read_manifest
from spoof_suite.cli import app
from spoof_suite.sim.benign import EVENT_TYPES, insert_legs
from spoof_suite.sim.synth import load_config, read_events, synthesize, write_synth
from spoof_suite.sim.trajectory import Leg


def test_synth_reproducible_and_flagged(tmp_path: Path) -> None:
    cfg = small_config(tmp_path)
    write_synth(cfg, 1, tmp_path / "a")
    write_synth(cfg, 1, tmp_path / "b")
    write_synth(cfg, 2, tmp_path / "c")
    for f in ("obs.jsonl", "manifest.json", "benign_events.json"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()
    assert (tmp_path / "a/obs.jsonl").read_bytes() != (tmp_path / "c/obs.jsonl").read_bytes()
    m = read_manifest(tmp_path / "a")
    assert m.source.format == "sim" and m.synthetic and m.time.kind == "synthetic"
    assert m.receiver.provenance == "estimated"
    assert "per_message" in m.capabilities and "timestamps" in m.capabilities


def test_all_benign_events(tmp_path: Path, profile) -> None:  # type: ignore[no-untyped-def]
    cfg = load_config(small_config(tmp_path, events=list(EVENT_TYPES), duration=900, mean=40))
    res = synthesize(cfg, profile, 3)
    assert {e.type for e in res.events} == set(EVENT_TYPES)
    for e in res.events:
        msgs = [o for o in res.observations if o.icao == e.icao]
        assert msgs, e
        if e.type == "dropout":
            assert e.removed > 0
            assert not [o for o in msgs if e.t_start <= o.t <= e.t_end]
        if e.type == "integrity_dip":
            dip = [o for o in msgs if o.nic is not None and e.t_start <= o.t <= e.t_end]
            assert all(o.nic == e.params["nic"] for o in dip)
    speeds = [o.gs_kt for o in res.observations if o.gs_kt is not None]
    assert max(speeds) < 600


def test_unknown_event_rejected(tmp_path: Path, profile) -> None:  # type: ignore[no-untyped-def]
    cfg = load_config(small_config(tmp_path, events=["barrel_roll"]))
    with pytest.raises(ValueError, match="unknown benign event"):
        synthesize(cfg, profile, 1)


def test_insert_legs() -> None:
    legs = insert_legs([Leg(100.0)], 40.0, [Leg(10.0, turn_rate_deg_s=3)])
    assert [leg.duration_s for leg in legs] == [40.0, 10.0, 60.0]
    assert insert_legs([Leg(10.0)], 50.0, [Leg(5.0)])[-1].duration_s == 5.0


def test_cli(tmp_path: Path) -> None:
    from _support import MAIN

    runner = CliRunner()
    r = runner.invoke(
        app, ["synth", str(small_config(tmp_path)), "--out", str(tmp_path / "o"), "--seed", "4"]
    )
    assert r.exit_code == 0, r.output
    assert (
        read_events(tmp_path / "o") == []
        and json.loads((tmp_path / "o/benign_events.json").read_text()) == []
    )
    r = runner.invoke(
        app,
        [
            "profile",
            str(MAIN / "fixtures/recordings/hesperus_testtxt"),
            "--out",
            str(tmp_path / "p.json"),
        ],
    )
    assert r.exit_code == 0, r.output
