from pathlib import Path

import pytest
from _support import TESTTXT_REC
from typer.testing import CliRunner

from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import read_manifest
from spoof_suite.cli import app
from spoof_suite.injector.attacks.base import Attack, register
from spoof_suite.injector.engine import InjectionError, inject, read_scenario
from spoof_suite.injector.specs import parse_spec
from spoof_suite.labels import read_answer_key

GHOST = {"type": "ghost", "tier": "T2", "count": 2, "cite": {"sources": ["S1", "S3"]}}


def test_clean_scenario_is_a_copy(tmp_path: Path) -> None:
    m = inject(TESTTXT_REC, [], 1, tmp_path / "c")
    src = list(read_observations(TESTTXT_REC / "obs.jsonl"))
    out = list(read_observations(tmp_path / "c" / "obs.jsonl"))
    assert src == out
    labels, truth = read_answer_key(tmp_path / "c")
    assert labels == [] and truth.attacks == [] and truth.exposure
    assert m.kind == "clean" and m.layer == "post_receiver"
    assert m.source.credit and "Group 10" in m.source.credit
    rm = read_manifest(tmp_path / "c")
    assert rm.synthetic is False and rm.source.format == "hesperus-json"


def test_labels_cover_exactly_changed_messages(tmp_path: Path) -> None:
    specs = [
        parse_spec(GHOST),
        parse_spec(
            {"type": "path_shift", "tier": "T1", "offset_km": 2, "cite": {"sources": ["S1"]}}
        ),
    ]
    inject(TESTTXT_REC, specs, 3, tmp_path / "s")
    src = {o.id: o for o in read_observations(TESTTXT_REC / "obs.jsonl")}
    out = list(read_observations(tmp_path / "s" / "obs.jsonl"))
    labels, truth = read_answer_key(tmp_path / "s")
    by_id = {r.id: r for r in labels}
    assert [o.id for o in out] == list(range(len(out)))
    legit = [o for o in out if o.id not in by_id]
    # every legit message is an unchanged source message, in the original order
    src_list = list(src.values())
    modified_src = {r.src_id for r in labels if r.action == "modified"}
    expected = [o for o in src_list if o.id not in modified_src]
    assert [(o.t, o.icao, o.kind) for o in legit] == [(o.t, o.icao, o.kind) for o in expected]
    for r in labels:
        o = out[r.id]
        if r.action == "modified":
            assert r.src_id is not None and r.orig is not None
            s = src[r.src_id]
            for f in r.changed or []:
                assert getattr(s, f) == r.orig[f] and getattr(o, f) != r.orig[f]
    assert {a.type for a in truth.attacks} == {"ghost", "path_shift"}
    for a in truth.attacks:
        assert a.cite.sources


def test_rejections(tmp_path: Path) -> None:
    dup = parse_spec(
        {"type": "dup_icao", "tier": "T2", "separation_km": 30, "cite": {"sources": ["S2"]}}
    )
    with pytest.raises(InjectionError, match="per_message"):
        inject(TESTTXT_REC, [dup], 1, tmp_path / "d")
    rep = parse_spec({"type": "replay", "tier": "T1", "delay_s": 300, "cite": {"sources": ["S2"]}})
    with pytest.raises(InjectionError, match="replay needs"):
        inject(TESTTXT_REC, [rep], 1, tmp_path / "r")
    with pytest.raises(InjectionError, match="same attack_id"):
        inject(TESTTXT_REC, [parse_spec(GHOST), parse_spec(GHOST)], 1, tmp_path / "x")
    t3 = parse_spec({**GHOST, "tier": "T3"})
    with pytest.raises(InjectionError, match="receiver"):
        inject(TESTTXT_REC, [t3], 1, tmp_path / "t3")


def test_register_requires_citations() -> None:
    with pytest.raises(TypeError):

        @register
        class Bad(Attack):  # noqa: F841
            type = "ghost"

    with pytest.raises(ValueError):

        @register
        class Bad2(Attack):  # noqa: F841
            type = "ghost"
            CITATIONS = ("S404",)
            ORIGIN = "x"


def test_cli(tmp_path: Path, repo: Path) -> None:
    r = CliRunner().invoke(
        app,
        [
            "inject",
            str(TESTTXT_REC),
            "--out",
            str(tmp_path / "o"),
            "--seed",
            "2",
            "--spec",
            str(repo / "configs/attacks/ghost-t2.toml"),
            "--split",
            "dev",
            "--tag",
            "x",
        ],
    )
    assert r.exit_code == 0, r.output
    s = read_scenario(tmp_path / "o")
    assert s.split == "dev" and s.tags == ["x"] and s.counts["attacks"] == 3
    r = CliRunner().invoke(
        app,
        [
            "inject",
            str(TESTTXT_REC),
            "--out",
            str(tmp_path / "p"),
            "--spec",
            str(repo / "configs/attacks/dup-icao-30km-t2.toml"),
        ],
    )
    assert r.exit_code == 1 and "per_message" in r.output
