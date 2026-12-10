from __future__ import annotations

from pathlib import Path

import pytest

SUITE = Path(__file__).resolve().parents[2]  # SpoofingTestSuite/
MAIN = SUITE.parent  # repository root: core pipeline, shared recordings and captures


@pytest.fixture
def repo() -> Path:
    """The SpoofingTestSuite folder (its configs, docs, fixtures and planning)."""
    return SUITE


@pytest.fixture
def main_repo() -> Path:
    return MAIN


@pytest.fixture
def fixtures_dir() -> Path:
    return SUITE / "fixtures"


@pytest.fixture
def main_fixtures_dir() -> Path:
    return MAIN / "fixtures"
