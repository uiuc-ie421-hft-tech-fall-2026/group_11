from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo() -> Path:
    return REPO


@pytest.fixture
def test_txt() -> Path:
    return REPO / "group_10_project-main" / "cesium_app" / "src" / "test.txt"


@pytest.fixture
def fixtures_dir() -> Path:
    return REPO / "fixtures"
