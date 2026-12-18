from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def repo() -> Path:
    return REPO


@pytest.fixture
def test_txt() -> Path:
    return REPO / "fixtures" / "hesperus" / "test.txt"


@pytest.fixture
def fixtures_dir() -> Path:
    return REPO / "fixtures"


@pytest.fixture
def scratch_dsn() -> Iterator[str]:
    """A new, empty database on the ADSB_TEST_DSN server, dropped afterwards. Tests never write
    to the database ADSB_TEST_DSN names: it may hold real data."""
    server = os.environ.get("ADSB_TEST_DSN")
    if server is None:
        pytest.skip("set ADSB_TEST_DSN to run against PostgreSQL")
    name = f"adsb_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
        try:
            yield make_conninfo(server, dbname=name)
        finally:
            admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
