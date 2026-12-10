from pathlib import Path

import pytest
from _support import REPO

from spoof_suite.injector.specs import parse_spec
from spoof_suite.scenarios.suite import SuiteConfig, expand, load_suite

ATTACKS = REPO / "configs" / "suites"


def _cfg(**over: object) -> SuiteConfig:
    data: dict[str, object] = {
        "name": "t",
        "test_rf": {"power_offset_db": 3.0},
        "bases": [
            {"id": "d", "split": "dev", "synth": "x.toml", "seed": 1},
            {"id": "c", "split": "dev", "synth": "x.toml", "seed": 2, "events": []},
            {"id": "e", "split": "dev", "synth": "x.toml", "seed": 4, "events": ["turn"]},
            {"id": "t", "split": "test", "synth": "x.toml", "seed": 3},
        ],
        "groups": [
            {
                "kind": "attack",
                "bases": ["d"],
                "specs": ["../attacks/ghost-t2.toml"],
                "seeds": [1, 2],
            },
            {"kind": "attack", "bases": ["t"], "specs": ["../attacks/ghost-t2.toml"], "seeds": [9]},
            {"kind": "clean", "bases": ["c"]},
            {"kind": "hard_negative", "bases": ["e"]},
        ],
    }
    data.update(over)
    return SuiteConfig.model_validate(data)


def test_expand_names_splits_and_test_rf() -> None:
    plans = expand(_cfg(), ATTACKS)
    names = [p.name for p in plans]
    assert names == [
        "d-ghost-T2-s1",
        "d-ghost-T2-s2",
        "t-ghost-T2-s9",
        "c-clean-s0",
        "e-hard_negative-s0",
    ]
    test_plan = plans[2]
    assert test_plan.split == "test"
    assert test_plan.specs[0]["rf_model"] == {
        "kind": "attacker_site",
        "power_offset_db": 3.0,
        "sigma_db": 1.5,
        "fixed_dbfs": -20.0,
    }
    assert "rf_model" not in plans[0].specs[0]
    assert set(plans[0].tags) == {"attack", "ghost", "T2"}


def test_tiers_and_sweep_expand() -> None:
    cfg = _cfg(
        groups=[
            {
                "kind": "attack",
                "bases": ["d"],
                "specs": ["../attacks/path-shift-2km-t1.toml"],
                "tiers": ["T0", "T1", "T3"],
                "sweep": {"offset_km": [0.5, 2]},
                "seeds": [1],
            }
        ]
    )
    plans = expand(cfg, ATTACKS)
    assert len(plans) == 6
    assert plans[0].name == "d-path-shift-2km-T0-offset_km0p5-s1"
    t3 = [p for p in plans if "T3" in p.tags]
    assert t3 and all(
        parse_spec(p.specs[0]).resolved_rf().kind == "distance_consistent" for p in t3
    )


def test_shared_attack_seed_across_splits_is_rejected() -> None:
    groups = [
        {"kind": "attack", "bases": ["d"], "specs": ["../attacks/ghost-t2.toml"], "seeds": [1]},
        {"kind": "attack", "bases": ["t"], "specs": ["../attacks/ghost-t2.toml"], "seeds": [1]},
    ]
    with pytest.raises(ValueError, match="both dev and test"):
        expand(_cfg(groups=groups), ATTACKS)


def test_shared_synth_base_across_splits_is_rejected() -> None:
    bases = [
        {"id": "d", "split": "dev", "synth": "x.toml", "seed": 1},
        {"id": "t", "split": "test", "synth": "x.toml", "seed": 1},
    ]
    with pytest.raises(ValueError, match="both splits"):
        expand(
            _cfg(
                bases=bases,
                groups=[{"kind": "attack", "bases": ["d"], "specs": ["../attacks/ghost-t2.toml"]}],
            ),
            ATTACKS,
        )


def test_test_split_needs_test_rf() -> None:
    groups = [{"kind": "attack", "bases": ["t"], "specs": ["../attacks/ghost-t2.toml"]}]
    with pytest.raises(ValueError, match="test_rf"):
        expand(_cfg(test_rf=None, groups=groups), ATTACKS)


@pytest.mark.parametrize(
    ("groups", "match"),
    [
        (
            [{"kind": "attack", "bases": ["nope"], "specs": ["../attacks/ghost-t2.toml"]}],
            "unknown base",
        ),
        ([{"kind": "hard_negative", "bases": ["d"]}], "needs a base with events"),
        ([{"kind": "clean", "bases": ["d"]}], "events = \\[\\]"),
        ([{"kind": "clean", "bases": ["c"]}, {"kind": "clean", "bases": ["c"]}], "duplicate"),
    ],
)
def test_bad_groups(groups: list[dict[str, object]], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        expand(_cfg(groups=groups), ATTACKS)


def test_model_validation() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        _cfg(bases=[{"id": "x", "split": "dev"}])
    with pytest.raises(ValueError, match="need a seed"):
        _cfg(bases=[{"id": "x", "split": "dev", "synth": "a.toml"}])
    with pytest.raises(ValueError, match="need specs"):
        _cfg(groups=[{"kind": "attack", "bases": ["d"]}])
    with pytest.raises(ValueError, match="no specs"):
        _cfg(groups=[{"kind": "clean", "bases": ["c"], "specs": ["a"]}])
    with pytest.raises(ValueError, match="duplicate base"):
        expand(
            _cfg(bases=[{"id": "d", "split": "dev", "synth": "x", "seed": 1}] * 2, groups=[]),
            ATTACKS,
        )


@pytest.mark.parametrize("name", ["ci-mini.toml", "core-v1.toml"])
def test_shipped_suites_expand(name: str) -> None:
    path = REPO / "configs" / "suites" / name
    plans = expand(load_suite(path), path.parent)
    assert {p.split for p in plans} == {"dev", "test"}
    assert {p.kind for p in plans} == {"attack", "clean", "hard_negative"}


def test_bad_path_is_clear(tmp_path: Path) -> None:
    p = tmp_path / "s.toml"
    p.write_text('name = "x"\nbases = []\ngroups = []\nextra = 1\n')
    with pytest.raises(ValueError):
        load_suite(p)
