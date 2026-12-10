from pathlib import Path

import pytest
from _support import PROFILE, TESTTXT_REC

from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import read_manifest
from spoof_suite.geo import haversine_m
from spoof_suite.injector.engine import inject
from spoof_suite.injector.specs import parse_spec
from spoof_suite.labels import read_answer_key
from spoof_suite.sim.profile import load_profile


def _ghost(tier: str, count: int = 3, **kw: object) -> object:
    return parse_spec(
        {"type": "ghost", "tier": tier, "count": count, "cite": {"sources": ["S3"]}, **kw}
    )


def _run(rec: Path, out: Path, spec: object, seed: int = 1) -> tuple[list, list, object]:  # type: ignore[type-arg]
    inject(rec, [spec], seed, out)  # type: ignore[list-item]
    obs = list(read_observations(next(out.glob("obs.jsonl*"))))
    labels, truth = read_answer_key(out)
    return obs, labels, truth


def test_ghosts_on_testtxt(tmp_path: Path) -> None:
    src_icaos = {o.icao for o in read_observations(TESTTXT_REC / "obs.jsonl")}
    obs, labels, truth = _run(TESTTXT_REC, tmp_path / "g", _ghost("T2"))
    assert len(truth.attacks) == 3
    prefixes = {c.value for c in load_profile(PROFILE).icao_prefixes}
    for a in truth.attacks:
        assert a.icao not in src_icaos and a.icao[:2] in prefixes
        msgs = [o for o in obs if o.icao == a.icao]
        assert {o.kind for o in msgs} <= {"position", "snapshot"}
        assert all(o.id in {r.id for r in labels} for o in msgs)
        assert a.t_onset == min(o.t for o in msgs) and a.t_end == max(o.t for o in msgs)


def test_tiers_on_synth(tmp_path: Path, synth_rec: Path) -> None:
    profile_joint = None
    obs2, labels2, truth2 = _run(synth_rec, tmp_path / "t2", _ghost("T2", 4))
    rec = read_manifest(synth_rec).receiver
    for a in truth2.attacks:
        msgs = [o for o in obs2 if o.icao == a.icao]
        pos = [o for o in msgs if o.lat is not None]
        first = pos[0]
        d = haversine_m(rec.lat, rec.lon, first.lat, first.lon)  # type: ignore[arg-type]
        assert d > 300_000 or (first.alt_baro_ft or 0) < 3500
        # T1+: reported velocity matches the path
        vel = [o for o in msgs if o.gs_kt is not None]
        assert vel and max(o.gs_kt for o in vel) < 700  # type: ignore[type-var]
    del profile_joint
    obs0, _, truth0 = _run(synth_rec, tmp_path / "t0", _ghost("T0", 3))
    a = truth0.attacks[0]
    assert a.rf_model == "fixed"
    rssi = {o.rssi_dbfs for o in obs0 if o.icao == a.icao}
    assert rssi == {-20.0}


def test_t3_needs_and_uses_receiver(tmp_path: Path, synth_rec: Path) -> None:
    obs, _, truth = _run(synth_rec, tmp_path / "t3", _ghost("T3", 1))
    assert truth.attacks[0].rf_model == "distance_consistent"
    with pytest.raises(Exception, match="receiver"):
        _run(TESTTXT_REC, tmp_path / "x", _ghost("T3", 1))
