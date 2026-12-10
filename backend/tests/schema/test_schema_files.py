from pathlib import Path

from adsb_trust.schema.export import drift, export, schemas


def test_committed_schemas_match_code(repo: Path) -> None:
    assert drift(repo / "docs" / "schema") == [], "run: uv run adsbt schema export"


def test_export_and_drift_detection(tmp_path: Path) -> None:
    export(tmp_path)
    assert drift(tmp_path) == []
    (tmp_path / "observation.v1.json").write_text("{}")
    assert drift(tmp_path) == ["observation.v1.json"]


def test_schemas_have_ids() -> None:
    for name, s in schemas().items():
        assert s["$id"].endswith(name)
