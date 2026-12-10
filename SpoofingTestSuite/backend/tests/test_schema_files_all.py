from pathlib import Path

from spoof_suite.schema_files import drift, export, schemas


def test_all_committed_schemas_match(repo: Path) -> None:
    assert drift(repo / "docs" / "schema") == []


def test_export_and_drift(tmp_path: Path) -> None:
    export(tmp_path)
    assert drift(tmp_path) == []
    (tmp_path / "truth.v1.json").write_text("{}")
    assert drift(tmp_path) == ["truth.v1.json"]
    assert {"labels.v1.json", "truth.v1.json", "scenario.v1.json"} <= set(schemas())
