from __future__ import annotations

import json
import socket
import threading
from pathlib import Path
from typing import Any

import psycopg
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.db import live_writer, loader
from adsb_trust.schema.observation import Observation


def test_live_writer_spools_when_db_down_and_drains_on_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spool = tmp_path / "spool"
    cfg = live_writer.LiveWriterConfig(
        spool_dir=spool,
        batch_size=2,
        flush_interval_s=0.05,
        reconnect_base_s=0.01,
        reconnect_max_s=0.02,
    )
    writer = live_writer.LiveBeastWriter(cfg)

    obs = Observation(
        v=1,
        id=0,
        t=1_700_000_000.0,
        src="beast",
        icao="4840d6",
        kind="position",
        lat=52.25,
        lon=5.27,
    )

    # Simulate DB failure -> batch goes to spool
    monkeypatch.setattr(writer, "_ensure_db", lambda: (_ for _ in ()).throw(OSError("db down")))
    assert writer._write_with_retry([obs]) is False
    assert writer.health.db_errors == 1
    assert writer.health.spooled_batches == 1
    assert len(list(spool.glob("spool-*.jsonl"))) == 1

    # Simulate DB recovery -> spool drains
    written_batches: list[int] = []
    monkeypatch.setattr(writer, "_ensure_db", lambda: (object(), object()))

    def fake_load_batch(
        _conn: object, batch: list[Observation], _ids: object, **_kw: object
    ) -> loader.LoadStats:
        written_batches.append(len(batch))
        return loader.LoadStats(observations_in=len(batch), messages_inserted=len(batch))

    monkeypatch.setattr(live_writer, "load_batch", fake_load_batch)
    monkeypatch.setattr(live_writer, "ensure_hours", lambda _conn, _times: 0)
    writer._drain_spool()
    assert written_batches == [1]
    assert list(spool.glob("spool-*.jsonl")) == []
    health_data = json.loads(writer.health_json())
    assert health_data["msgs_written"] == 1


def test_live_writer_reads_beast_stream_and_flushes(
    tmp_path: Path, fixtures_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    beast_bytes = (fixtures_dir / "captures" / "sample.beast").read_bytes()
    client_sock, server_sock = socket.socketpair()
    server_sock.sendall(beast_bytes)
    server_sock.close()

    calls = 0

    def fake_create_connection(_addr: tuple[str, int], timeout: float = 1.0) -> socket.socket:
        nonlocal calls
        calls += 1
        if calls == 1:
            return client_sock
        raise OSError("done")

    monkeypatch.setattr(socket, "create_connection", fake_create_connection)

    cfg = live_writer.LiveWriterConfig(
        host="127.0.0.1",
        port=30005,
        spool_dir=tmp_path / "spool",
        batch_size=10,
        flush_interval_s=0.05,
        reconnect_base_s=0.01,
        reconnect_max_s=0.02,
    )
    writer = live_writer.LiveBeastWriter(cfg)
    monkeypatch.setattr(writer, "_ensure_db", lambda: (object(), object()))
    monkeypatch.setattr(live_writer, "ensure_hours", lambda _conn, _times: 0)
    monkeypatch.setattr(
        live_writer,
        "load_batch",
        lambda _c, batch, _i, **_kw: loader.LoadStats(observations_in=len(batch)),
    )

    health = writer.run(duration_s=0.25)
    assert health.msgs_received > 0
    assert health.msgs_written == health.msgs_received


def test_live_writer_queue_full_spills_to_disk(tmp_path: Path) -> None:
    cfg = live_writer.LiveWriterConfig(max_queue_batches=1, spool_dir=tmp_path / "spool")
    writer = live_writer.LiveBeastWriter(cfg)
    obs = Observation(v=1, id=0, t=1_700_000_000.0, src="beast", icao="4840d6", kind="other")
    writer._enqueue([obs])
    writer._enqueue([obs])  # queue full -> spills to spool_dir
    assert writer.health.spooled_batches == 1


def test_cli_db_write_and_prune(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    res = runner.invoke(app, ["db", "write", "--beast", "invalid-address"])
    assert res.exit_code == 2
    assert "--beast must be HOST:PORT" in res.stderr

    monkeypatch.setattr(
        "adsb_trust.db.cli.LiveBeastWriter.run",
        lambda self, duration_s=None, on_status=None: live_writer.WriterHealth(
            msgs_received=3, msgs_written=3, batches_written=1
        ),
    )
    res_ok = runner.invoke(app, ["db", "write", "--beast", "127.0.0.1:30005", "--duration", "0.1"])
    assert res_ok.exit_code == 0
    assert "received=3, written=3" in res_ok.stdout

    monkeypatch.setattr(
        "adsb_trust.db.cli.prune_partitions",
        lambda _dsn, keep_days: ["messages_2026_12_01"],
    )
    res_prune = runner.invoke(app, ["db", "prune", "--keep-days", "7"])
    assert res_prune.exit_code == 0
    assert "dropped 1 partition(s)" in res_prune.stdout

    def fail_conn(_dsn: str) -> Any:
        raise psycopg.OperationalError("refused")

    monkeypatch.setattr(psycopg, "connect", fail_conn)
    res_load_err = runner.invoke(app, ["db", "load", "pyproject.toml", "--beast"])
    assert res_load_err.exit_code == 2
    assert "could not connect to PostgreSQL" in res_load_err.stderr

    # Suppress unused thread warning in type-checkers
    assert threading.active_count() >= 1
