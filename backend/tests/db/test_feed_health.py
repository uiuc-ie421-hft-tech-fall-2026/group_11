"""Against a real PostgreSQL (plan 06-02): a decoder that goes away, a writer that restarts, and the
health report. Each test makes its own database on the server of ADSB_TEST_DSN.
"""

from __future__ import annotations

import os
import socket
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.db import health, live_writer, loader, migrate


@pytest.fixture
def dsn() -> Iterator[str]:
    server = os.environ.get("ADSB_TEST_DSN")
    if server is None:
        pytest.skip("set ADSB_TEST_DSN to run against PostgreSQL")
    name = f"adsb_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as admin:
        admin.execute(f'CREATE DATABASE "{name}"')
        try:
            target = make_conninfo(server, dbname=name)
            migrate.migrate(target)
            yield target
        finally:
            admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')


def query(dsn: str, sql: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(dsn) as conn:
        return conn.execute(sql).fetchall()


class FlakyDecoder:
    """A Beast server that is up, then down (port closed) for ``down_s``, then up again."""

    def __init__(self, data: bytes, up_s: float, down_s: float) -> None:
        self.data, self.up_s, self.down_s = data, up_s, down_s
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        self.port = probe.getsockname()[1]
        probe.close()
        self.down_at = self.up_at = 0.0
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _serve_once(self, last: bool) -> None:
        with socket.socket() as lsock:
            lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            lsock.bind(("127.0.0.1", self.port))
            lsock.listen()
            if last:
                self.up_at = time.time()
            conn, _ = lsock.accept()
            with conn:
                conn.sendall(self.data)
                time.sleep(self.up_s)
            if not last:
                self.down_at = time.time()

    def _run(self) -> None:
        self._serve_once(last=False)
        time.sleep(self.down_s)
        self._serve_once(last=True)


def writer_for(dsn: str, port: int, spool: Path) -> live_writer.LiveBeastWriter:
    cfg = live_writer.LiveWriterConfig(
        port=port,
        dsn=dsn,
        target=loader.LoadTarget(
            site_name="ohare", receiver_name="pluto1", antenna_name="rx1", source_kind="beast-live"
        ),
        spool_dir=spool,
        flush_interval_s=0.05,
        reconnect_base_s=0.05,
        reconnect_max_s=0.1,
        status_interval_s=0.1,
    )
    return live_writer.LiveBeastWriter(cfg)


def test_feed_outage_and_writer_restart_are_gaps_without_duplicates(
    dsn: str, fixtures_dir: Path, tmp_path: Path
) -> None:
    data = (fixtures_dir / "captures" / "sample.beast").read_bytes()
    feed = FlakyDecoder(data, up_s=0.8, down_s=1.5)
    feed.thread.start()
    first = writer_for(dsn, feed.port, tmp_path / "spool")
    h1 = first.run(duration_s=3.6)
    feed.thread.join(timeout=5)

    assert h1.msgs_received > 0 and h1.msgs_written == h1.msgs_received
    (feed_gap,) = query(dsn, "SELECT gap_start, gap_end FROM feed_gaps WHERE reason = 'feed'")
    outage = feed.up_at - feed.down_at
    recorded = (feed_gap[1] - feed_gap[0]).total_seconds()
    # starts when the drop was seen, ends at the first reconnect after the decoder is back
    assert feed_gap[0].timestamp() >= feed.down_at - 0.05
    assert outage - 0.1 <= recorded <= outage + 0.3

    (status,) = query(dsn, "SELECT stopped_at, covered_until, msgs_written FROM writer_status")
    assert status[0] is not None and status[1] is not None and status[2] == h1.msgs_written
    covered = status[1].timestamp()

    # a batch the first run had stored but still had in its spool (killed before deleting it)
    batch = list(live_writer.BeastDecoder(use_wall_clock=True).feed(data))
    with psycopg.connect(dsn) as conn:
        ids = loader.ensure_target_ids(conn, first.cfg.target)
        conn.commit()
        loader.load_batch(conn, batch, ids)
    receptions_before = query(dsn, "SELECT count(*) FROM receptions")[0][0]
    first._spool_batch(batch)

    # the writer restarts 1 s later against a decoder that is up again
    time.sleep(1.0)
    again = FlakyDecoder(data, up_s=0.3, down_s=0)
    again.port = feed.port
    srv = threading.Thread(target=again._serve_once, kwargs={"last": True}, daemon=True)
    srv.start()
    second = writer_for(dsn, feed.port, tmp_path / "spool")
    h2 = second.run(duration_s=0.8)
    srv.join(timeout=2)

    (writer_gap,) = query(dsn, "SELECT gap_start, gap_end FROM feed_gaps WHERE reason = 'writer'")
    assert writer_gap[0].timestamp() == pytest.approx(covered, abs=1e-3)
    assert writer_gap[1].timestamp() <= again.up_at + 0.3
    # the spooled batch added nothing; the second run's own frames are new receptions
    assert list((tmp_path / "spool").glob("spool-*.jsonl")) == []
    added = query(dsn, "SELECT count(*) FROM receptions")[0][0] - receptions_before
    assert 0 < added <= h2.msgs_received
    stored_twice = query(
        dsn,
        """SELECT count(*) - count(DISTINCT (r.antenna_id, r.decoder_id, r.t_recv, m.dedup_key))
           FROM receptions r JOIN messages m ON m.message_id = r.message_id AND m.t = r.t""",
    )[0][0]
    assert stored_twice == 0

    with psycopg.connect(dsn) as conn:
        rows = health.writer_health(conn, datetime.now(UTC))
    (row,) = rows
    assert (row.receiver, row.antenna, row.state, row.feed_up) == (
        "pluto1",
        "rx1",
        "stopped",
        False,
    )
    assert row.gaps_24h == 2 and row.lag_s is None
    assert row.msgs_per_s > 0


def test_running_and_silent_writers(dsn: str) -> None:
    w = live_writer.LiveBeastWriter(
        live_writer.LiveWriterConfig(
            dsn=dsn, target=loader.LoadTarget(antenna_name="rx2", source_kind="beast-live")
        )
    )
    w._feed_up = True
    w._covered = time.time() - 0.5
    w._write_status()
    with psycopg.connect(dsn) as conn:
        (row,) = health.writer_health(conn, datetime.now(UTC))
        assert row.state == "running" and row.feed_up and row.lag_s is not None
        assert 0.4 <= row.lag_s < 5
        later = datetime.fromtimestamp(time.time() + 60, tz=UTC)
        (row,) = health.writer_health(conn, later)
        assert row.state == "silent" and not row.feed_up and row.lag_s is None
    w._close_db()

    res = CliRunner().invoke(app, ["db", "health", "--dsn", dsn])
    assert res.exit_code == 0, res.output
    assert "default/rx2" in res.stdout and "running" in res.stdout
    res = CliRunner().invoke(app, ["db", "health", "--dsn", dsn, "--json"])
    assert '"antenna": "rx2"' in res.stdout


def test_writer_recovers_when_its_rows_are_deleted(
    dsn: str, fixtures_dir: Path, tmp_path: Path
) -> None:
    """Someone empties the tables while a writer runs (on 2026-12-17 a test did): the writer makes
    its site, antenna and session again instead of spooling forever."""
    data = (fixtures_dir / "captures" / "sample.beast").read_bytes()
    feed = FlakyDecoder(data, up_s=1.0, down_s=0.5)
    feed.thread.start()
    writer = writer_for(dsn, feed.port, tmp_path / "spool")

    def wipe() -> None:
        time.sleep(0.6)  # after the first frames are stored, before the decoder comes back
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("TRUNCATE sites, decoders, aircraft CASCADE")

    threading.Thread(target=wipe, daemon=True).start()
    h = writer.run(duration_s=3.5)
    feed.thread.join(timeout=5)

    assert h.db_errors >= 1
    assert list((tmp_path / "spool").glob("spool-*.jsonl")) == []  # all stored in the end
    ((antennas, sessions, receptions),) = query(
        dsn,
        """SELECT (SELECT count(*) FROM antennas WHERE name = 'rx1'),
                  (SELECT count(*) FROM writer_status), (SELECT count(*) FROM receptions)""",
    )
    assert antennas == 1 and sessions == 1 and receptions > 0
