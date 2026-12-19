"""Project rule: cite everything and credit previous groups (.planning/CONVENTIONS.md)."""

from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "adsb_trust"
MODULES = sorted(
    p
    for d in ("ingest", "wire", "drift", "predict", "geometry", "direction")
    for p in (SRC / d).glob("*.py")
    if p.name != "__init__.py"
)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_module_docstring_has_sources(path: Path) -> None:
    head = path.read_text().split('"""')[1]
    assert "Sources:" in head, f"{path.name}: add a Sources: section to the module docstring"


def test_credits_name_previous_groups(repo: Path) -> None:
    text = (repo / "CREDITS.md").read_text()
    for name in (
        "Group 10",
        "Hesperus",
        "Derek Warner",
        "Vani Ramesh",
        "Sirihaasa Nallamothu",
        "Swetha Yegappan",
        "Group 5",
        "Kaan Yigit",
        "Jonathan Wang",
        "Maison Wu",
        "Bartu Koksal",
        "MIT",
        "pyModeS",
        "dump1090",
        "readsb",
    ):
        assert name in text, name


def test_reused_data_credited_where_used(repo: Path) -> None:
    for rel in (
        "backend/src/adsb_trust/ingest/hesperus_json.py",
        "fixtures/captures/README.md",
        "fixtures/recordings/hesperus_testtxt/README.md",
        "docs/recording-format.md",
    ):
        assert "Group 10" in (repo / rel).read_text(), rel
