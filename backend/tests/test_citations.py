"""Project rule: cite everything and credit previous groups (.planning/CONVENTIONS.md)."""

from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "adsb_trust"
MODULES = sorted(
    p
    for d in ("ingest", "wire", "labels", "injector", "injector/attacks", "sim", "scenarios")
    for p in (SRC / d).glob("*.py")
    if p.name != "__init__.py"
)


@pytest.mark.parametrize("path", MODULES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_module_docstring_has_sources(path: Path) -> None:
    head = path.read_text().split('"""')[1]
    if path.name.startswith("_"):
        return
    assert "Sources:" in head, f"{path.name}: add a Sources: section to the module docstring"


def test_credits_name_group_10(repo: Path) -> None:
    text = (repo / "CREDITS.md").read_text()
    for name in (
        "Group 10",
        "Hesperus",
        "Derek Warner",
        "Vani Ramesh",
        "Sirihaasa Nallamothu",
        "Swetha Yegappan",
        "MIT",
        "pyModeS",
        "dump1090",
    ):
        assert name in text


def test_reused_data_credited_where_used(repo: Path) -> None:
    for rel in (
        "backend/src/adsb_trust/ingest/hesperus_json.py",
        "fixtures/captures/README.md",
        "fixtures/recordings/hesperus_testtxt/README.md",
        "docs/protocol/ws-v1.md",
        "docs/recording-format.md",
    ):
        assert "Group 10" in (repo / rel).read_text(), rel


def test_package_inits_cite_sources() -> None:
    for d in ("labels", "injector", "sim", "scenarios"):
        head = (SRC / d / "__init__.py").read_text().split('"""')[1]
        assert "Sources:" in head, d


def test_source_registry_matches_research(repo: Path) -> None:
    from adsb_trust.sources import registry

    research = (
        repo / ".planning/phases/02-spoof-injection-and-answer-key/02-RESEARCH.md"
    ).read_text()
    for key, src in registry().items():
        assert f"| {key} |" in research, key
        assert src.ref and src.url and src.status
