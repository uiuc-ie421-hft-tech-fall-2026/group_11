from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import psycopg
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.db import health

ROW = health.WriterHealthRow(
    site="ohare",
    receiver="pluto1",
    antenna="rx1",
    decoder="readsb",
    session_id=3,
    source="127.0.0.1:30005",
    state="running",
    feed_up=True,
    msgs_per_s=812.5,
    lag_s=None,
    queue_batches=0,
    spool_batches=2,
    msgs_received=10,
    msgs_written=10,
    db_errors=1,
    tcp_reconnects=0,
    gaps_24h=1,
    gap_s_24h=61.5,
    heartbeat_age_s=0.4,
)


def test_readsb_samples(tmp_path: Path) -> None:
    assert health.readsb_samples(tmp_path) is None
    (tmp_path / "stats.json").write_text("not json")
    assert health.readsb_samples(tmp_path) is None
    (tmp_path / "stats.json").write_text(json.dumps({"last1min": {}}))
    assert health.readsb_samples(tmp_path) is None
    local = {"samples_processed": 100, "samples_dropped": 2, "samples_lost": 0, "signal": -17.0}
    (tmp_path / "stats.json").write_text(json.dumps({"last1min": {"local": local}}))
    assert health.readsb_samples(tmp_path) == {
        "samples_processed": 100,
        "samples_dropped": 2,
        "samples_lost": 0,
    }


def test_format_report() -> None:
    text = health.format_report([ROW], {"samples_dropped": 2})
    assert "pluto1/rx1" in text and "running" in text and "up" in text and "812.5" in text
    assert "1 (61.5 s)" in text
    assert text.endswith("readsb, last minute: dropped=2")
    stopped = health.format_report(
        [health.WriterHealthRow(**{**ROW.__dict__, "state": "stopped"})], None
    )
    assert " - " in stopped and "readsb" not in stopped.splitlines()[-1][:6]
    assert "no writer has run yet" in health.format_report([], None)


def test_report_json_leaves_out_unknown_values() -> None:
    data = json.loads(health.report_json([ROW], {"samples_lost": 0}))
    assert "lag_s" not in data["writers"][0]
    assert data["writers"][0]["spool_batches"] == 2
    assert data["readsb_samples_last1min"] == {"samples_lost": 0}
    assert "readsb_samples_last1min" not in json.loads(health.report_json([], None))


def test_cli_health_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*_a: Any, **_k: Any) -> Any:
        raise psycopg.OperationalError("refused")

    monkeypatch.setattr(psycopg, "connect", refused)
    res = CliRunner().invoke(app, ["db", "health"])
    assert res.exit_code == 2 and "could not connect" in res.stderr

    class Conn:
        def __enter__(self) -> Conn:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

    def no_table(*_a: Any, **_k: Any) -> Any:
        raise psycopg.errors.UndefinedTable("writer_status")

    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_k: Conn())
    monkeypatch.setattr("adsb_trust.db.cli.writer_health", no_table)
    res = CliRunner().invoke(app, ["db", "health"])
    assert res.exit_code == 2 and "adsbt db migrate" in res.stderr


def test_cli_health_watch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class Conn:
        def __enter__(self) -> Conn:
            return self

        def __exit__(self, *_a: object) -> None:
            return None

    calls = 0

    def rows(*_a: Any, **_k: Any) -> list[health.WriterHealthRow]:
        nonlocal calls
        calls += 1
        if calls > 2:
            raise KeyboardInterrupt
        return [ROW]

    monkeypatch.setattr(psycopg, "connect", lambda *_a, **_k: Conn())
    monkeypatch.setattr("adsb_trust.db.cli.writer_health", rows)
    monkeypatch.setattr("adsb_trust.db.cli.time.sleep", lambda _s: None)
    res = CliRunner().invoke(app, ["db", "health", "--watch", "1", "--json-dir", str(tmp_path)])
    assert res.exit_code == 0 and res.stdout.count("pluto1/rx1") == 2
