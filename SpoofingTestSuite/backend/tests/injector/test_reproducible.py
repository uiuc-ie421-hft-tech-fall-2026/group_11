import filecmp
from pathlib import Path

from _support import TESTTXT_REC

from spoof_suite.injector.engine import inject
from spoof_suite.injector.specs import AttackSpec, Target, load_spec


def _spec(path: Path) -> AttackSpec:
    """Load a shipped spec; test.txt is only ~9 s long, so accept any target."""
    spec = load_spec(path)
    return spec.model_copy(update={"target": Target()}) if hasattr(spec, "target") else spec


def _same(a: Path, b: Path) -> bool:
    cmp = filecmp.dircmp(a, b)
    files = [
        "obs.jsonl",
        "manifest.json",
        "scenario.json",
        "truth/labels.jsonl",
        "truth/truth.json",
    ]
    return (
        not cmp.left_only
        and not cmp.right_only
        and all((a / f).read_bytes() == (b / f).read_bytes() for f in files)
    )


def test_byte_identical_and_seed_sensitive(tmp_path: Path, repo: Path, synth_rec: Path) -> None:
    specs = [
        _spec(repo / "configs/attacks" / n)
        for n in ("ghost-t2.toml", "path-shift-2km-t1.toml", "drift-paper-t2.toml")
    ]
    inject(TESTTXT_REC, specs, 5, tmp_path / "a", name="s")
    inject(TESTTXT_REC, specs, 5, tmp_path / "b", name="s")
    inject(TESTTXT_REC, specs, 6, tmp_path / "c")
    assert _same(tmp_path / "a", tmp_path / "b")
    assert (tmp_path / "a/obs.jsonl").read_bytes() != (tmp_path / "c/obs.jsonl").read_bytes()
    all_specs = specs + [
        load_spec(repo / "configs/attacks" / n)
        for n in ("replay-new-icao.toml", "dup-icao-30km-t2.toml", "drift-position-20ms-t2.toml")
    ]
    all_specs = [s for s in all_specs if s.type != "drift" or s.field == "position"]
    inject(synth_rec, all_specs, 5, tmp_path / "d", gz=True, name="s")
    inject(synth_rec, all_specs, 5, tmp_path / "e", gz=True, name="s")
    for f in (
        "obs.jsonl.gz",
        "manifest.json",
        "scenario.json",
        "truth/labels.jsonl",
        "truth/truth.json",
    ):
        assert (tmp_path / "d" / f).read_bytes() == (tmp_path / "e" / f).read_bytes(), f


def test_adding_an_attack_keeps_the_others(tmp_path: Path, repo: Path) -> None:
    g = load_spec(repo / "configs/attacks/ghost-t2.toml")
    p = _spec(repo / "configs/attacks/path-shift-2km-t1.toml")
    inject(TESTTXT_REC, [g], 5, tmp_path / "a")
    inject(TESTTXT_REC, [g, p], 5, tmp_path / "b")
    from spoof_suite.labels import read_answer_key

    ta = read_answer_key(tmp_path / "a")[1]
    tb = read_answer_key(tmp_path / "b")[1]
    ga = [(a.icao, a.t_onset, a.n_messages) for a in ta.attacks]
    gb = [(a.icao, a.t_onset, a.n_messages) for a in tb.attacks if a.type == "ghost"]
    assert ga == gb
