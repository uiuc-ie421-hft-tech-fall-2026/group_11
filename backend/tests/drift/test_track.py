import json
from pathlib import Path

import pytest
from helpers import need_readsb, surface
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift.config import DriftConfig, DriftConfigError, DriftSettings, StreamConfig
from adsb_trust.drift.measure import Difference
from adsb_trust.drift.simulate import SimConfig, write_sim
from adsb_trust.drift.track import Report, make_method

# aircraft -> (from, to, its own phase)
Planes = dict[int, tuple[float, float, float]]


def config(**settings: object) -> DriftConfig:
    s = DriftSettings(window_s=10, baseline_s=20, min_stop_s=4, **settings)  # type: ignore[arg-type]
    streams = (StreamConfig("rx1", Path("a")), StreamConfig("rx2", Path("b")))
    return DriftConfig("rx1", streams, (41.98, -87.9), s)


def track(
    planes: Planes,
    seconds: int,
    per_s: float = 0.0,
    jump: dict[int, tuple[float, float]] | None = None,
    **settings: object,
) -> list[Report]:
    """All aircraft see the same drift; ``jump`` turns one aircraft by some degrees from a time."""
    method = make_method(config(**settings))
    out = []
    for t in range(seconds):
        for icao, (first, last, own) in planes.items():
            if not first <= t < last:
                continue
            at, by = (jump or {}).get(icao, (1e9, 0.0))
            phase = own + per_s * t + (by if t >= at else 0.0)
            d = Difference((phase + 180) % 360 - 180, 0.01 * per_s * t, per_s * t, 0.9)
            m = surface(t + icao % 7 / 10, icao, odd=bool(t % 2), differences={"rx2": d})
            out += method.add(m)
    return out + method.finish(float(seconds))


def test_shared_change_is_drift_even_past_half_a_circle() -> None:
    got = track({1: (0, 100, 170), 2: (0, 100, -20), 3: (0, 100, 60)}, 100, per_s=3.0)
    assert [r.start for r in got] == [10.0 * k for k in range(10)]
    last = got[-1]
    assert last.phase_deg == pytest.approx(270, abs=0.5)
    assert last.gain_db == pytest.approx(2.7, abs=0.01)
    assert last.time_ns == pytest.approx(270, abs=0.5)
    assert last.confidence == "ok" and last.alerts == ("phase", "gain", "time")


def test_drift_carries_on_while_aircraft_change() -> None:
    planes = {1: (0, 60, 10), 2: (0, 60, 50), 3: (30, 120, -90), 4: (30, 120, 120)}
    last = track(planes, 120, per_s=0.5)[-1]
    assert last.phase_deg == pytest.approx(55, abs=0.5) and last.since == 0.0


def test_one_aircraft_that_changes_is_left_out() -> None:
    planes = {k: (0, 60, 30.0 * k) for k in (1, 2, 3)}
    last = track(planes, 60, jump={2: (30, 40.0)})[-1]
    assert last.phase_deg == pytest.approx(0, abs=0.01)
    assert last.left_out == ("000002/1",) and last.planes == 2 and not last.alerts


def test_one_aircraft_does_not_carry_the_baseline() -> None:
    """Aircraft 1 is alone for a while and changes; the later ones must not inherit that."""
    planes = {1: (0, 120, 0), 2: (0, 30, 90), 3: (60, 120, 45), 4: (60, 120, -45)}
    got = track(planes, 120, jump={1: (40, 100.0)})
    alone = got[5]
    assert alone.confidence == "low" and alone.reason == "only 1 aircraft" and not alone.alerts
    assert "starts again" in (got[6].reason or "") and got[-1].since == 60.0
    assert got[-1].phase_deg == pytest.approx(0, abs=0.01)
    assert not any(r.alerts for r in got)


def test_disagreement_is_reported_not_averaged_away() -> None:
    got = track({1: (0, 60, 0), 2: (0, 60, 0)}, 60, jump={1: (30, 80.0)})
    assert got[3].reason == "the aircraft disagree" and not got[3].alerts
    assert "starts again" in (got[4].reason or "") and got[5].confidence == "ok"


def test_empty_window_has_no_values() -> None:
    (first, *_), last = (g := track({1: (0, 20, 0), 2: (0, 20, 0)}, 40)), g[-1]
    assert first.reason == "baseline starts here"
    assert last.confidence == "none" and last.phase_deg is None and last.planes == 0


def test_unknown_method() -> None:
    with pytest.raises(DriftConfigError, match="have stopped_planes"):
        make_method(config(method="magic"))


def test_run_reports_the_simulated_drift(tmp_path: Path) -> None:
    need_readsb()
    write_sim(SimConfig(seconds=50.0), tmp_path)  # 30 degrees, 0.5 dB and 20 ns per minute
    out = tmp_path / "r.jsonl"
    res = CliRunner().invoke(app, ["drift", "run", str(tmp_path / "drift.toml"), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "DRIFT: phase" in res.output
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(rows) == 5 and "left_out" not in rows[-1]
    assert rows[-1]["phase_deg"] == pytest.approx(20.0, abs=3.0)
    assert rows[-1]["gain_db"] == pytest.approx(0.33, abs=0.2)
    assert rows[-1]["time_ns"] == pytest.approx(13.3, abs=10.0)
    (tmp_path / "rx2.toml").unlink()
    res = CliRunner().invoke(app, ["drift", "run", str(tmp_path / "drift.toml")])
    assert res.exit_code == 2 and "error:" in res.output
