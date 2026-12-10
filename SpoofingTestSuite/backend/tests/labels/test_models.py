from pathlib import Path

import pytest
from pydantic import ValidationError

from spoof_suite.labels import (
    AttackTruth,
    Cite,
    LabelRow,
    Magnitude,
    Truth,
    check_consistency,
    read_answer_key,
    write_answer_key,
)


def _attack(**kw: object) -> AttackTruth:
    base: dict[str, object] = dict(
        attack_id="atk-1",
        type="ghost",
        tier="T2",
        icao="abc123",
        t_onset=1.0,
        t_end=5.0,
        magnitude=Magnitude(name="count", value=1, unit="aircraft"),
        rf_model="attacker_site",
        params={},
        cite=Cite(sources=["S1"]),
        n_messages=2,
    )
    base.update(kw)
    return AttackTruth.model_validate(base)


def test_label_rules() -> None:
    LabelRow(id=5, attack_id="a", action="injected")
    LabelRow(id=5, attack_id="a", action="modified", changed=["lat"], orig={"lat": 1.0}, src_id=4)
    with pytest.raises(ValidationError):
        LabelRow(id=5, attack_id="a", action="modified", changed=["lat"], orig={}, src_id=4)
    with pytest.raises(ValidationError):
        LabelRow(id=5, attack_id="a", action="modified", changed=["lat"], orig={"lat": 1.0})
    with pytest.raises(ValidationError):
        LabelRow(id=5, attack_id="a", action="injected", src_id=3)


def test_attack_rules() -> None:
    _attack()
    with pytest.raises(ValidationError):
        _attack(t_onset=6.0)
    with pytest.raises(ValidationError):
        _attack(tier="T9")
    with pytest.raises(ValidationError):
        _attack(cite={"sources": []})
    with pytest.raises(ValidationError):
        _attack(cite={"sources": ["NOPE"]})


def test_truth_consistency() -> None:
    truth = Truth(scenario="s", attacks=[_attack()], benign_events=[], exposure={})
    rows = [
        LabelRow(id=1, attack_id="atk-1", action="injected"),
        LabelRow(id=3, attack_id="atk-1", action="injected"),
    ]
    check_consistency(truth, rows)
    with pytest.raises(ValueError):
        check_consistency(truth, rows[:1])
    with pytest.raises(ValueError):
        check_consistency(truth, list(reversed(rows)))
    with pytest.raises(ValueError):
        check_consistency(truth, [LabelRow(id=1, attack_id="zzz", action="injected")])
    with pytest.raises(ValidationError):
        Truth(scenario="s", attacks=[_attack(), _attack()], benign_events=[], exposure={})


def test_io_roundtrip_and_bytes(tmp_path: Path) -> None:
    truth = Truth(scenario="s", attacks=[_attack()], benign_events=[], exposure={"abc": 3.0})
    rows = [
        LabelRow(id=1, attack_id="atk-1", action="injected"),
        LabelRow(id=3, attack_id="atk-1", action="injected", offset=2.5),
    ]
    h1 = write_answer_key(tmp_path / "a", rows, truth)
    h2 = write_answer_key(tmp_path / "b", rows, truth)
    assert h1 == h2
    assert (tmp_path / "a/truth/labels.jsonl").read_bytes() == (
        tmp_path / "b/truth/labels.jsonl"
    ).read_bytes()
    labels, t2 = read_answer_key(tmp_path / "a")
    assert labels == rows and t2 == truth
