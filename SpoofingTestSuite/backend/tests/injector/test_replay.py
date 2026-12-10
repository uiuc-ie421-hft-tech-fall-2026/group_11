from pathlib import Path

import pytest
from _support import TESTTXT_REC

from adsb_trust.recording.jsonl import read_observations
from spoof_suite.injector.engine import InjectionError, inject
from spoof_suite.injector.specs import parse_spec
from spoof_suite.labels import read_answer_key


def _spec(**kw: object) -> object:
    base = {
        "type": "replay",
        "tier": "T1",
        "delay_s": 200,
        "segment_s": 90,
        "min_segment_s": 60,
        "cite": {"sources": ["S2", "S9"]},
    }
    base.update(kw)
    return parse_spec(base)


def test_new_icao_replay(tmp_path: Path, synth_rec: Path) -> None:
    inject(synth_rec, [_spec(mode="new_icao")], 2, tmp_path / "n")  # type: ignore[list-item]
    labels, truth = read_answer_key(tmp_path / "n")
    a = truth.attacks[0]
    seg = a.params["src_segment"]
    obs = list(read_observations(tmp_path / "n/obs.jsonl"))
    replayed = [obs[r.id] for r in labels]
    assert all(r.action == "injected" for r in labels)
    assert {o.icao for o in replayed} == {a.icao} and a.icao != seg["icao"]
    assert a.t_onset >= seg["t_start"] + 199.9
    originals = [
        o
        for o in obs
        if o.icao == seg["icao"] and o.lat is not None and seg["t_start"] <= o.t <= seg["t_end"]
    ]
    replay_pos = {(o.lat, o.lon) for o in replayed if o.lat is not None}
    assert {(o.lat, o.lon) for o in originals} >= replay_pos  # verbatim path


def test_same_icao_after_original_left(tmp_path: Path, synth_rec: Path) -> None:
    inject(synth_rec, [_spec(mode="same_icao", target={"min_positions": 20})], 2, tmp_path / "s")  # type: ignore[list-item]
    labels, truth = read_answer_key(tmp_path / "s")
    a = truth.attacks[0]
    obs = list(read_observations(tmp_path / "s/obs.jsonl"))
    legit = [o for o in obs if o.icao == a.icao and o.id not in {r.id for r in labels}]
    assert max(o.t for o in legit) < a.t_onset
    assert a.target_icao == a.icao and a.params["mode"] == "same_icao"


def test_offset_and_too_short(tmp_path: Path, synth_rec: Path) -> None:
    inject(synth_rec, [_spec(mode="new_icao", offset_km=20)], 2, tmp_path / "o")  # type: ignore[list-item]
    _, truth = read_answer_key(tmp_path / "o")
    assert truth.attacks[0].params["verbatim_path"] is False
    with pytest.raises(InjectionError, match="replay needs"):
        inject(TESTTXT_REC, [_spec()], 1, tmp_path / "t")  # type: ignore[list-item]
    with pytest.raises(InjectionError):
        inject(synth_rec, [_spec(delay_s=550)], 1, tmp_path / "late")  # type: ignore[list-item]
