from pathlib import Path

import pytest

from spoof_suite.injector.specs import (
    attack_id,
    canonical_json,
    load_spec,
    parse_spec,
    spec_sha256,
)

REPO = Path(__file__).resolve().parents[3]  # SpoofingTestSuite/


def test_ghost_toml(tmp_path: Path) -> None:
    p = tmp_path / "g.toml"
    p.write_text(
        'type = "ghost"\ntier = "T2"\ncount = 3\n'
        'rf_model = { kind = "attacker_site", power_offset_db = 3.0 }\n'
        '[cite]\nsources = ["S1", "S3"]\n'
    )
    s = load_spec(p)
    assert s.type == "ghost" and s.count == 3
    assert s.resolved_rf().power_offset_db == 3.0


@pytest.mark.parametrize(
    "data",
    [
        {"type": "ghost", "tier": "T2"},
        {"type": "ghost", "tier": "T2", "cite": {"sources": []}},
        {"type": "ghost", "tier": "T2", "cite": {"sources": ["S999"]}},
        {
            "type": "ghost",
            "tier": "T3",
            "cite": {"sources": ["S1"]},
            "rf_model": {"kind": "attacker_site"},
        },
        {
            "type": "ghost",
            "tier": "T1",
            "cite": {"sources": ["S1"]},
            "rf_model": {"kind": "distance_consistent"},
        },
        {"type": "drift", "tier": "T1", "cite": {"sources": ["S5"]}, "field": "mass", "rate": 1},
        {"type": "nope", "tier": "T1", "cite": {"sources": ["S5"]}},
    ],
)
def test_invalid(data: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        parse_spec(data, origin="x.toml")


def test_defaults_and_hash() -> None:
    s = parse_spec(
        {
            "type": "drift",
            "tier": "T3",
            "field": "altitude",
            "rate": 82,
            "cite": {"sources": ["S5"]},
        }
    )
    assert s.resolved_rf().kind == "distance_consistent"
    assert s.unit == "ft/msg"
    assert canonical_json(s) == canonical_json(parse_spec(s.model_dump(mode="json")))
    assert attack_id(s) == f"drift-{spec_sha256(s)[:8]}"
    t0 = parse_spec({"type": "ghost", "tier": "T0", "cite": {"sources": ["S1"]}})
    assert t0.resolved_rf().kind == "fixed"


def test_committed_specs_parse() -> None:
    specs = sorted((REPO / "configs" / "attacks").glob("*.toml"))
    for p in specs:
        load_spec(p)
