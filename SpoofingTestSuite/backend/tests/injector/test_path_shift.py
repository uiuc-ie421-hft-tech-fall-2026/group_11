from pathlib import Path

from _support import TESTTXT_REC

from adsb_trust.recording.jsonl import read_observations
from spoof_suite.geo import haversine_m
from spoof_suite.injector.engine import inject
from spoof_suite.injector.specs import parse_spec
from spoof_suite.labels import read_answer_key


def _spec(**kw: object) -> object:
    base = {
        "type": "path_shift",
        "tier": "T1",
        "offset_km": 2,
        "bearing_deg": 90,
        "cite": {"sources": ["S1"]},
    }
    base.update(kw)
    return parse_spec(base)


def test_offset_from_onset_only(tmp_path: Path) -> None:
    inject(TESTTXT_REC, [_spec()], 4, tmp_path / "p")  # type: ignore[list-item]
    labels, truth = read_answer_key(tmp_path / "p")
    a = truth.attacks[0]
    obs = list(read_observations(tmp_path / "p/obs.jsonl"))
    for r in labels:
        o = obs[r.id]
        assert o.icao == a.target_icao and o.t >= a.t_onset
        if "lat" in (r.changed or []):
            d = haversine_m(r.orig["lat"], r.orig["lon"], o.lat, o.lon)  # type: ignore[index,arg-type]
            assert abs(d - 2000) < 15
            assert o.lon > r.orig["lon"]  # type: ignore[operator,index]
            assert len(repr(o.lat).split(".")[1]) <= 6
    early = [o for o in obs if o.icao == a.target_icao and o.t < a.t_onset]
    assert all(o.id not in {r.id for r in labels} for o in early)
    assert a.magnitude.value == 2 and a.magnitude.unit == "km"


def test_rotation_and_gate(tmp_path: Path, synth_rec: Path) -> None:
    inject(synth_rec, [_spec(offset_km=10, rotate_deg=20, onset_fraction=0.5)], 4, tmp_path / "r")  # type: ignore[list-item]
    labels, truth = read_answer_key(tmp_path / "r")
    assert truth.attacks[0].passes_speed_gate is False
    assert any("track_deg" in (r.changed or []) for r in labels)
    inject(
        synth_rec,
        [_spec(tier="T0", offset_km=10, rotate_deg=20, onset_fraction=0.5)],
        4,
        tmp_path / "r0",
    )  # type: ignore[list-item]
    labels0, _ = read_answer_key(tmp_path / "r0")
    assert not any("track_deg" in (r.changed or []) for r in labels0)
