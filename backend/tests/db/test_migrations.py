from __future__ import annotations

import os
from contextlib import nullcontext
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.db import migrate as db_migrate


class _FakeResult:
    def __init__(self, rows: list[tuple[Any, ...]] | None = None) -> None:
        self._rows = rows or []

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class _FakeConn:
    def __init__(self, applied: set[str] | None = None, scalar: int = 42) -> None:
        self.applied: set[str] = set(applied or ())
        self.scalar = scalar
        self.executed: list[tuple[str, Any]] = []
        self.committed = False

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def transaction(self) -> nullcontext[None]:
        return nullcontext()

    def commit(self) -> None:
        self.committed = True

    def execute(self, sql: str, params: Any = None) -> _FakeResult:
        self.executed.append((sql, params))
        if "SELECT version FROM schema_migrations" in sql:
            return _FakeResult([(v,) for v in sorted(self.applied)])
        if "INSERT INTO schema_migrations" in sql and params:
            self.applied.add(str(params[0]))
        if "SELECT adsb_ensure_hours" in sql:
            return _FakeResult([(self.scalar,)])
        if "FROM pg_inherits" in sql:
            return _FakeResult(
                [
                    ("messages_2026_12_01",),
                    ("messages_2026_12_08_23",),
                    ("messages_2026_12_09_00",),
                    ("receptions_2026_12_08_23",),
                    ("messages_2026_12_15",),
                    ("unrelated_table",),
                ]
            )
        return _FakeResult()


def test_resolve_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert db_migrate.resolve_dsn() == db_migrate.DEFAULT_DSN
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host:5432/db")
    assert db_migrate.resolve_dsn() == "postgresql://u:p@host:5432/db"
    assert db_migrate.resolve_dsn("postgresql://explicit") == "postgresql://explicit"


def test_initial_migration_present_and_has_expected_tables() -> None:
    migrations = db_migrate.list_migrations()
    assert [m.version for m in migrations] == [
        "001_initial",
        "002_hourly_and_message_types",
        "003_feed_health",
    ]
    health_sql = migrations[2].path.read_text("utf-8")
    assert "CREATE TABLE IF NOT EXISTS writer_status" in health_sql
    assert "CREATE TABLE IF NOT EXISTS feed_gaps" in health_sql
    sql = migrations[0].path.read_text("utf-8")
    for table in (
        "sites",
        "receivers",
        "antennas",
        "decoders",
        "capture_sessions",
        "iq_files",
        "aircraft_types",
        "aircraft",
        "callsigns",
        "messages",
        "receptions",
        "positions",
        "velocities",
        "identifications",
        "integrities",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql
    assert "adsb_ensure_partitions" in sql
    assert db_migrate.list_migrations(Path("/nonexistent-dir")) == []


def test_migrate_and_status_with_fake_conn(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _FakeConn()
    monkeypatch.setattr(psycopg, "connect", lambda dsn: conn)

    applied = db_migrate.migrate("postgresql://fake")
    assert applied == ["001_initial", "002_hourly_and_message_types", "003_feed_health"]
    assert "001_initial" in conn.applied

    # Second run is a no-op
    assert db_migrate.migrate("postgresql://fake") == []

    status = db_migrate.migration_status("postgresql://fake")
    assert status == [
        ("001_initial", True),
        ("002_hourly_and_message_types", True),
        ("003_feed_health", True),
    ]


def test_ensure_partitions_with_fake_conn(monkeypatch: pytest.MonkeyPatch) -> None:
    conn = _FakeConn(scalar=18)
    monkeypatch.setattr(psycopg, "connect", lambda dsn: conn)

    start = datetime(2026, 12, 11, 22, 30, tzinfo=UTC)
    assert db_migrate.ensure_partitions("postgresql://fake", start=start, hours=3) == 3 * 18
    hours = [params[0] for sql, params in conn.executed if "adsb_ensure_hours" in sql]
    assert [h.isoformat()[:13] for h in hours] == [
        "2026-12-11T22",
        "2026-12-11T23",
        "2026-12-12T00",
    ]


def test_cli_db_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    conn = _FakeConn(scalar=6)
    monkeypatch.setattr(psycopg, "connect", lambda dsn: conn)

    res = runner.invoke(app, ["db", "migrate"])
    assert res.exit_code == 0
    assert (
        "applied migrations: 001_initial, 002_hourly_and_message_types, 003_feed_health"
        in res.stdout
    )

    res2 = runner.invoke(app, ["db", "migrate"])
    assert res2.exit_code == 0
    assert "up to date" in res2.stdout

    res3 = runner.invoke(app, ["db", "status"])
    assert res3.exit_code == 0
    assert "001_initial: applied" in res3.stdout

    res4 = runner.invoke(app, ["db", "ensure-partitions", "--start", "2026-12-11", "--hours", "1"])
    assert res4.exit_code == 0
    assert "created 6 new partition(s)" in res4.stdout

    dropped = db_migrate.prune_partitions(
        "postgresql://fake", keep_days=7, today=date(2026, 12, 16)
    )
    assert dropped == [
        "messages_2026_12_01",
        "receptions_2026_12_08_23",
        "messages_2026_12_08_23",
    ]

    res5 = runner.invoke(app, ["db", "prune", "--keep-days", "0"])
    assert res5.exit_code == 2


def test_cli_db_handles_connection_error(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()

    def fail(_dsn: str) -> Any:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(psycopg, "connect", fail)

    for args in (["db", "migrate"], ["db", "status"], ["db", "ensure-partitions"]):
        res = runner.invoke(app, args)
        assert res.exit_code == 2
        assert "could not connect to PostgreSQL" in res.stderr


@pytest.mark.skipif(
    "ADSB_TEST_DSN" not in os.environ,
    reason="set ADSB_TEST_DSN to run live PostgreSQL migration test",
)
def test_live_postgres_migration() -> None:
    dsn = os.environ["ADSB_TEST_DSN"]
    db_migrate.migrate(dsn)
    assert db_migrate.migrate(dsn) == []
    status = dict(db_migrate.migration_status(dsn))
    assert status["001_initial"] is True
    assert db_migrate.ensure_partitions(dsn, hours=2) >= 0
