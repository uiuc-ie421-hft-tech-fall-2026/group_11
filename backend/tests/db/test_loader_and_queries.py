from __future__ import annotations

import os
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.db import loader, migrate, queries
from adsb_trust.schema.observation import Observation


class _FakeCopy:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self.rows = rows

    def __enter__(self) -> _FakeCopy:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def write_row(self, row: tuple[Any, ...]) -> None:
        self.rows.append(row)


class _FakeCursor:
    def __init__(
        self,
        rows: list[tuple[Any, ...]] | None = None,
        rowcount: int = 1,
        copy_sink: list[Any] | None = None,
    ) -> None:
        self._rows = rows or []
        self.rowcount = rowcount
        self._copy_sink = copy_sink if copy_sink is not None else []

    def fetchall(self) -> list[tuple[Any, ...]]:
        return self._rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def copy(self, _sql: str) -> _FakeCopy:
        return _FakeCopy(self._copy_sink)


class _FakeLoaderConn:
    def __init__(self) -> None:
        self.copied_rows: list[tuple[Any, ...]] = []
        self.queries_run: list[str] = []

    def __enter__(self) -> _FakeLoaderConn:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def transaction(self) -> nullcontext[None]:
        return nullcontext()

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(copy_sink=self.copied_rows)

    def execute(self, sql: str, params: Any = None) -> _FakeCursor:
        self.queries_run.append(sql)
        if "RETURNING site_id" in sql:
            return _FakeCursor([(1,)])
        if "RETURNING receiver_id" in sql:
            return _FakeCursor([(2,)])
        if "RETURNING antenna_id" in sql:
            return _FakeCursor([(3,)])
        if "RETURNING decoder_id" in sql:
            return _FakeCursor([(4,)])
        if "RETURNING session_id" in sql:
            return _FakeCursor([(5,)])
        return _FakeCursor(rowcount=2)


def _sample_obs() -> list[Observation]:
    return [
        Observation(
            v=1,
            id=0,
            t=1_700_000_000.0,
            src="beast",
            icao="4840d6",
            kind="position",
            lat=52.25,
            lon=5.27,
            alt_baro_ft=35000,
            rssi_dbfs=-12.5,
            raw="8d4840d6202cc371c32ce0576098",
            df=17,
            tc=11,
            crc_ok=True,
        ),
        Observation(
            v=1,
            id=1,
            t=1_700_000_001.0,
            src="sbs",
            icao="4840d6",
            kind="velocity",
            gs_kt=450.0,
            track_deg=90.0,
            vrate_fpm=0,
            callsign="KLM1023",
            nic=8,
        ),
    ]


def test_dedup_key_differs_by_raw_vs_fields() -> None:
    obs_raw, obs_no_raw = _sample_obs()
    assert len(loader.compute_dedup_key(obs_raw)) == 32
    assert len(loader.compute_dedup_key(obs_no_raw)) == 32
    assert loader.compute_dedup_key(obs_raw) != loader.compute_dedup_key(obs_no_raw)


def test_load_observations_uses_copy_and_staging_sql() -> None:
    conn = _FakeLoaderConn()
    stats = loader.load_observations(
        conn,  # type: ignore[arg-type]
        _sample_obs(),
        loader.LoadTarget(site_name="s1", receiver_name="r1", antenna_name="a1"),
        batch_size=10,
    )
    assert stats.observations_in == 2
    assert len(conn.copied_rows) == 2
    assert any("CREATE TEMP TABLE stage_obs" in q for q in conn.queries_run)
    assert any("INSERT INTO messages" in q for q in conn.queries_run)
    assert any("INSERT INTO receptions" in q for q in conn.queries_run)
    assert any("INSERT INTO positions" in q for q in conn.queries_run)
    assert any("INSERT INTO velocities" in q for q in conn.queries_run)
    assert any("INSERT INTO identifications" in q for q in conn.queries_run)
    assert any("INSERT INTO integrities" in q for q in conn.queries_run)


def test_load_recording_and_beast_cli(monkeypatch: pytest.MonkeyPatch, fixtures_dir: Path) -> None:
    conn = _FakeLoaderConn()
    monkeypatch.setattr(psycopg, "connect", lambda dsn: conn)
    runner = CliRunner()

    res_rec = runner.invoke(
        app,
        ["db", "load", str(fixtures_dir / "recordings" / "hesperus_testtxt"), "--receiver", "r1"],
    )
    assert res_rec.exit_code == 0
    assert "loaded " in res_rec.stdout

    res_beast = runner.invoke(
        app,
        [
            "db",
            "load",
            str(fixtures_dir / "captures" / "sample.beast"),
            "--beast",
            "--t0",
            "1700000000",
        ],
    )
    assert res_beast.exit_code == 0
    assert "loaded " in res_beast.stdout


def test_queries_with_fake_conn() -> None:
    t0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    t1 = t0 + timedelta(hours=1)

    class _QueryConn:
        def execute(self, sql: str, _params: Any = None) -> _FakeCursor:
            if "aircraft_count" in sql:
                return _FakeCursor([(t0, "r1", "ant1", 5)])
            if "FROM positions" in sql:
                return _FakeCursor([(t0, 41.8, -87.6, 30000, 450.0, 90.0)])
            return _FakeCursor([("r1", 100, -14.234, -22.0, -5.0)])

    hourly = queries.aircraft_per_hour_per_antenna(_QueryConn(), t0, t1)  # type: ignore[arg-type]
    assert hourly[0].aircraft_count == 5
    track = queries.aircraft_track(_QueryConn(), "4840D6", t0, t1)  # type: ignore[arg-type]
    assert track[0].lat == 41.8
    rstats = queries.receiver_message_stats(_QueryConn(), t0, t1)  # type: ignore[arg-type]
    assert rstats[0].avg_rssi_dbfs == -14.23


@pytest.mark.skipif(
    "ADSB_TEST_DSN" not in os.environ,
    reason="set ADSB_TEST_DSN to run live PostgreSQL loader and query tests",
)
def test_live_postgres_loader_dedup_and_queries(fixtures_dir: Path) -> None:
    dsn = os.environ["ADSB_TEST_DSN"]
    migrate.migrate(dsn)
    beast_file = fixtures_dir / "captures" / "sample.beast"
    t0 = 1_765_400_000.0

    with psycopg.connect(dsn) as conn:
        # Clean test tables for deterministic assertions
        conn.execute("TRUNCATE sites, decoders, aircraft CASCADE")
        conn.commit()

        s1 = loader.load_beast_file(
            conn,
            beast_file,
            loader.LoadTarget(receiver_name="rx1", antenna_name="ant1"),
            t0=t0,
        )
        assert s1.messages_inserted > 0
        assert s1.receptions_inserted == s1.messages_inserted

        # Re-loading the exact same input under the same antenna adds nothing (DB-04)
        s2 = loader.load_beast_file(
            conn,
            beast_file,
            loader.LoadTarget(receiver_name="rx1", antenna_name="ant1"),
            t0=t0,
        )
        assert s2.messages_inserted == 0
        assert s2.receptions_inserted == 0

        # Loading the same frames heard by a second antenna adds 0 messages, N receptions (DB-02)
        s3 = loader.load_beast_file(
            conn,
            beast_file,
            loader.LoadTarget(receiver_name="rx1", antenna_name="ant2"),
            t0=t0,
        )
        assert s3.messages_inserted == 0
        assert s3.receptions_inserted == s1.messages_inserted

        start = datetime.fromtimestamp(t0 - 60, tz=UTC)
        end = datetime.fromtimestamp(t0 + 3600, tz=UTC)
        hourly = queries.aircraft_per_hour_per_antenna(conn, start, end)
        assert len(hourly) == 2
        rstats = queries.receiver_message_stats(conn, start, end)
        assert rstats[0].message_count == s1.messages_inserted * 2
