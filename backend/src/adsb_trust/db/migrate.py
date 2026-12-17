"""Versioned SQL migration runner for the normalized PostgreSQL database."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg

from adsb_trust.db.loader import ensure_hours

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
    dsn: str | None = None, *, start: datetime | None = None, hours: int = 24
) -> int:
    """Create hourly partitions for ``hours`` hours from ``start`` (default: now)."""
    first = start or datetime.now(UTC)
    with psycopg.connect(resolve_dsn(dsn)) as conn:
        return ensure_hours(conn, (first + timedelta(hours=h) for h in range(hours)))


# Tables that point at messages come first: PostgreSQL refuses to drop what is still referred to.
EVENT_TABLES = (
    "receptions",
    "positions",
    "velocities",
    "identifications",
    "integrities",
    "altitude_replies",
    "identity_replies",
    "all_call_replies",
    "emergency_statuses",
    "target_states",
    "messages",
)
_PART_RE = re.compile(rf"^({'|'.join(EVENT_TABLES)})_(\d{{4}}_\d{{2}}_\d{{2}})(_\d{{2}})?$")


def prune_partitions(
    dsn: str | None = None,
    *,
    keep_days: int,
    today: date | None = None,
) -> list[str]:
    """Drop partitions of days before ``today - keep_days`` (UTC) and return their names."""
    if keep_days < 1:
        raise ValueError("keep_days must be >= 1")
    cutoff = (today or datetime.now(UTC).date()) - timedelta(days=keep_days)
    old: list[tuple[str, int, str, str]] = []
    with psycopg.connect(resolve_dsn(dsn)) as conn:
        rows = conn.execute(
            """
            SELECT c.relname
            FROM pg_inherits i
            JOIN pg_class c ON c.oid = i.inhrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = current_schema() AND c.relkind = 'r'
            ORDER BY c.relname
            """
        ).fetchall()
        conn.commit()
        for (relname,) in rows:
            m = _PART_RE.match(str(relname))
            if m and date.fromisoformat(m.group(2).replace("_", "-")) < cutoff:
                # day by day, and within a day everything that points at messages first
                order = EVENT_TABLES.index(m.group(1))
                old.append((m.group(2), order, m.group(1), str(relname)))
        for _, _, parent, name in sorted(old):  # one at a time, so writers are not held up for long
            with conn.transaction():
                conn.execute(f'ALTER TABLE "{parent}" DETACH PARTITION "{name}"')
                conn.execute(f'DROP TABLE "{name}"')
    return [name for *_, name in sorted(old)]
