from pathlib import Path

import pytest
from _support import TESTTXT_REC

from adsb_trust.recording.jsonl import read_observations
from spoof_suite.injector.engine import InjectionError, inject
from spoof_suite.injector.specs import parse_spec
from spoof_suite.labels import read_answer_key


def _spec(**kw: object) -> object:
    base = {"type": "drift", "tier": "T2", "cite": {"sources": ["S5"]}}
    base.update(kw)
    return parse_spec(base)


def _run(rec: Path, out: Path, spec: object) -> tuple:  # type: ignore[type-arg]
    inject(rec, [spec], 9, out)  # type: ignore[list-item]
    obs = list(read_observations(next(out.glob("obs.jsonl*"))))
    return obs, *read_answer_key(out)


def test_altitude_paper_preset(tmp_path: Path) -> None:
    obs, labels, truth = _run(TESTTXT_REC, tmp_path / "a", _spec(field="altitude", rate=82))
    alt_rows = [r for r in labels if "alt_baro_ft" in (r.changed or [])]
    assert alt_rows
    for k, r in enumerate(alt_rows, start=1):
        o = obs[r.id]
        assert r.offset == 82 * k
        assert o.alt_baro_ft % 25 == 0  # type: ignore[operator]
        assert abs(o.alt_baro_ft - (r.orig["alt_baro_ft"] + 82 * k)) <= 12.5  # type: ignore[operator,index]
    assert truth.attacks[0].magnitude.unit == "ft/msg"


def test_speed_and_heading(tmp_path: Path, synth_rec: Path) -> None:
    obs, labels, _ = _run(synth_rec, tmp_path / "s", _spec(field="speed", rate=1.9))
    assert all("gs_kt" in (r.changed or []) for r in labels)
    obs, labels, _ = _run(synth_rec, tmp_path / "h", _spec(field="heading", rate=1.0))
    for r in labels:
        assert 0 <= obs[r.id].track_deg < 360  # type: ignore[operator]


def test_position_drift_passes_gate(tmp_path: Path, synth_rec: Path) -> None:
    _, labels, truth = _run(
        synth_rec, tmp_path / "p", _spec(field="position", rate=20, bearing_deg=0)
    )
    a = truth.attacks[0]
    assert a.passes_speed_gate is True
    offs = [r.offset for r in labels if r.offset is not None]
    assert offs == sorted(offs) and offs[-1] > 100
    assert any("gs_kt" in (r.changed or []) for r in labels)  # T2 keeps velocity consistent


def test_no_target(tmp_path: Path) -> None:
    with pytest.raises(InjectionError, match="eligible"):
        inject(
            TESTTXT_REC,
            [_spec(field="altitude", rate=82, target={"min_positions": 999})],
            1,
            tmp_path / "n",
        )  # type: ignore[list-item]
