"""Database tests never write to the database ADSB_TEST_DSN names (it may hold real data): they
make their own on the same server and drop it afterwards."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import make_conninfo


@pytest.fixture
def scratch_dsn() -> Iterator[str]:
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
