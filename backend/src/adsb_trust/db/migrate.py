"""Versioned SQL migration runner for the normalized PostgreSQL database."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg

DEFAULT_DSN = "postgresql://adsb:adsb@localhost:5432/adsb"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


@dataclass(frozen=True)
class Migration:
    version: str
    path: Path


def resolve_dsn(dsn: str | None = None) -> str:
    """Return an explicit DSN, ``DATABASE_URL`` from the environment, or the local default."""
    return dsn or os.environ.get("DATABASE_URL") or DEFAULT_DSN


def list_migrations(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    """Return all ``*.sql`` migration files sorted by filename."""
    if not directory.exists():
        return []
    return [Migration(version=p.stem, path=p) for p in sorted(directory.glob("*.sql"))]


def _ensure_migrations_table(conn: psycopg.Connection[tuple[object, ...]]) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def applied_versions(conn: psycopg.Connection[tuple[object, ...]]) -> set[str]:
    """Return the set of migration versions already recorded in ``schema_migrations``."""
    _ensure_migrations_table(conn)
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {str(row[0]) for row in rows}


def migrate(dsn: str | None = None, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply all pending SQL migrations in order and return the newly applied versions."""
    migrations = list_migrations(directory)
    applied_now: list[str] = []
    with psycopg.connect(resolve_dsn(dsn)) as conn:
        done = applied_versions(conn)
        conn.commit()
        for m in migrations:
            if m.version in done:
                continue
            sql = m.path.read_text("utf-8")
            with conn.transaction():
                conn.execute(sql)
                conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s)",
                    (m.version,),
                )
            applied_now.append(m.version)
    return applied_now


def migration_status(
    dsn: str | None = None, directory: Path = MIGRATIONS_DIR
) -> list[tuple[str, bool]]:
    """Return ``(version, is_applied)`` for every known migration."""
    migrations = list_migrations(directory)
    with psycopg.connect(resolve_dsn(dsn)) as conn:
        done = applied_versions(conn)
        conn.commit()
    return [(m.version, m.version in done) for m in migrations]


def ensure_partitions(
    dsn: str | None = None,
    *,
    start_day: date | None = None,
    days: int = 7,
) -> int:
    """Create daily partitions for ``days`` starting at ``start_day`` (default: today UTC)."""
    day = start_day or datetime.now(UTC).date()
    with psycopg.connect(resolve_dsn(dsn)) as conn:
        row = conn.execute("SELECT adsb_ensure_partitions(%s, %s)", (day, days)).fetchone()
        conn.commit()
    return int(row[0]) if row is not None else 0


_PART_RE = re.compile(
    r"^(messages|receptions|positions|velocities|identifications|integrities)_(\d{4}_\d{2}_\d{2})$"
)


def prune_partitions(
    dsn: str | None = None,
    *,
    keep_days: int,
    today: date | None = None,
) -> list[str]:
    """Drop daily partitions strictly older than ``today - keep_days`` and return their names."""
    if keep_days < 1:
        raise ValueError("keep_days must be >= 1")
    cutoff = (today or datetime.now(UTC).date()) - timedelta(days=keep_days)
    dropped: list[str] = []
    with psycopg.connect(resolve_dsn(dsn)) as conn:
        rows = conn.execute(
            """
            SELECT c.relname
            FROM pg_inherits i
            JOIN pg_class c ON c.oid = i.inhrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = current_schema()
            ORDER BY c.relname
            """
        ).fetchall()
        with conn.transaction():
            for (relname,) in rows:
                name = str(relname)
                m = _PART_RE.match(name)
                if not m:
                    continue
                part_date = date.fromisoformat(m.group(2).replace("_", "-"))
                if part_date < cutoff:
                    conn.execute(f'DROP TABLE IF EXISTS "{name}"')
                    dropped.append(name)
    return dropped
