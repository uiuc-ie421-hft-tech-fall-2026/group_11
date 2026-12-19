"""Against a real PostgreSQL: what happens with several antennas, repeats and hours.

Each test makes its own database on the server of ADSB_TEST_DSN.
"""

from __future__ import annotations

import os
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from adsb_trust.db import loader, migrate
from adsb_trust.db.cli import _spool_name
from adsb_trust.db.details import DETAIL_COLS, details
from adsb_trust.ingest.beast import BeastDecoder, _LiveClock
from adsb_trust.ingest.cpr_pairing import parse_surface_ref
from adsb_trust.iq.traffic import acquisition_squitter, surface_position_stopped
from adsb_trust.schema.observation import Observation
from adsb_trust.wire.beast import BeastFrame, encode_frame

T0 = datetime(2026, 12, 8, 21, 30, tzinfo=UTC).timestamp()


@pytest.fixture
def dsn() -> Iterator[str]:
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


def squitter(t: float, icao: int = 0xDE0001) -> Observation:
    raw = acquisition_squitter(icao).lower()
    return Observation(
        v=1, id=0, t=t, src="beast", icao=f"{icao:06x}", kind="other", raw=raw, df=11, crc_ok=False
    )


def load(dsn: str, antenna: str, obs: list[Observation], batch_size: int = 50) -> loader.LoadStats:
    with psycopg.connect(dsn) as conn:
        target = loader.LoadTarget(receiver_name="box", antenna_name=antenna)
        return loader.load_observations(conn, obs, target, batch_size=batch_size)


def query(dsn: str, sql: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(dsn) as conn:
        return conn.execute(sql).fetchall()


def heard_by(dsn: str) -> list[int]:
    rows = query(dsn, "SELECT count(*) FROM receptions GROUP BY message_id, t ORDER BY 1")
    return [n for (n,) in rows]


def test_repeated_bytes_are_separate_messages(dsn: str) -> None:
    migrate.migrate(dsn)
    obs = [squitter(T0 + dt) for dt in (0.0, 0.003, 0.5, 1.0)]
    assert load(dsn, "a", obs).messages_inserted == 4
    again = load(dsn, "a", obs)
    assert again.messages_inserted == again.receptions_inserted == 0
    # the second antenna missed one; its clock is 0.4 ms behind
    other = load(dsn, "b", [squitter(T0 + dt + 0.0004) for dt in (0.0, 0.003, 1.0)])
    assert other.messages_inserted == 0 and other.receptions_inserted == 3
    assert heard_by(dsn) == [1, 2, 2, 2]
    assert query(dsn, "SELECT count(*) FROM all_call_replies") == [(4,)]


def test_many_antennas_at_once(dsn: str) -> None:
    """Same traffic on eight antennas, loaded together: no error, nothing lost or doubled."""
    migrate.migrate(dsn)
    # 40 aircraft, listed in a different order by each antenna, across an hour boundary
    start = T0 + 1800 - 5
    errors: list[Exception] = []
    gate = threading.Barrier(8)

    def antenna(n: int) -> None:
        obs = [squitter(start + k * 0.01 + n * 1e-5, 0xDE0000 + k % 40) for k in range(1000)]
        obs = [o for i in range(0, 1000, 50) for o in obs[i : i + 50][:: 1 if n % 2 else -1]]
        try:
            gate.wait()
            load(dsn, f"ant{n}", obs)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=antenna, args=(n,)) for n in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert errors == []
    assert heard_by(dsn) == [8] * 1000


def test_hours_upgrade_and_prune(dsn: str, tmp_path: Path) -> None:
    """A database from before hourly partitions keeps its data; old hours can be dropped."""
    first = migrate.list_migrations()[0].path
    (tmp_path / first.name).write_text(first.read_text())
    migrate.migrate(dsn, tmp_path)
    with psycopg.connect(dsn) as conn:
        conn.execute("SELECT adsb_ensure_partitions('2026-12-08', 1)")
        conn.execute("INSERT INTO aircraft (icao) VALUES ('de0001')")
        conn.execute(
            "INSERT INTO messages (t, icao, kind, dedup_key) "
            "VALUES ('2026-12-08 03:00Z', 'de0001', 'other', 'x')"
        )
    assert migrate.migrate(dsn) == [
        "002_hourly_and_message_types",
        "003_feed_health",
        "004_aircraft_registry",
    ]
    load(dsn, "a", [squitter(T0), squitter(T0 + 86400), squitter(T0 + 86400 + 3600)])
    tables = "SELECT DISTINCT tableoid::regclass::text FROM messages ORDER BY 1"
    assert query(dsn, tables) == [
        ("messages_2026_12_08",),
        ("messages_2026_12_09_21",),
        ("messages_2026_12_09_22",),
    ]
    dropped = migrate.prune_partitions(dsn, keep_days=1, today=date(2026, 12, 10))
    assert "messages_2026_12_08" in dropped and "messages_2026_12_09_21" not in dropped
    assert query(dsn, "SELECT count(*) FROM receptions") == [(2,)]


def test_deadlock_is_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    tries: list[int] = []

    def once(*_a: object) -> loader.LoadStats:
        tries.append(1)
        if len(tries) < 3:
            raise psycopg.errors.DeadlockDetected("x")
        return loader.LoadStats(observations_in=1)

    monkeypatch.setattr(loader, "_load_once", once)
    monkeypatch.setattr(loader, "ensure_hours", lambda *_a: 0)
    monkeypatch.setattr(loader.time, "sleep", lambda _s: None)
    ids = loader.TargetIds(1, 1, 1, 1, 1)
    assert loader.load_batch(None, [squitter(T0)], ids).observations_in == 1  # type: ignore[arg-type]
    tries.clear()
    with pytest.raises(psycopg.errors.DeadlockDetected):
        loader.load_batch(None, [squitter(T0)], ids, attempts=2)  # type: ignore[arg-type]


def test_details_of_other_message_types() -> None:
    def named(raw: str, df: int, tc: int | None, crc_ok: bool) -> dict[str, object]:
        values = zip(DETAIL_COLS, details(raw, df, tc, crc_ok), strict=True)
        return {k: v for k, v in values if v is not None}

    # example messages of the pyModeS documentation and tests (J. Sun)
    assert named("2a00516d492b80", 5, None, False)["reply_squawk"] == "0356"
    assert named("20001718029fcd", 4, None, False)["reply_alt_ft"] == 36000
    assert named(acquisition_squitter(0xDE0001).lower(), 11, None, False) == {"capability": 5}
    assert details("8d" + "00" * 13, 17, 28, False) == (None,) * len(DETAIL_COLS)


def test_parked_aircraft_get_a_position() -> None:
    frames = [surface_position_stopped(0xDE0001, 41.98, -87.9, odd=odd) for odd in (False, True)]
    data = b"".join(
        encode_frame(BeastFrame(0x33, 12_000_000 * (k + 1), 100, bytes.fromhex(f)))
        for k, f in enumerate(frames)
    )
    assert BeastDecoder().feed(data)[-1].lat is None
    last = BeastDecoder(surface_ref=parse_surface_ref("41.9,-87.8")).feed(data)[-1]
    assert last.lat == pytest.approx(41.98, abs=1e-4) and last.on_ground
    assert parse_surface_ref("kord")[0] == pytest.approx(41.98, abs=0.1)
    with pytest.raises(ValueError, match="out of range"):
        parse_surface_ref("91,0")


def test_live_clock_removes_network_delay() -> None:
    clock = _LiveClock()
    delays = [0.030, 0.001, 0.050, 0.020]
    got = [clock.at(float(k), 1000.0 + k + delays[k % 4]) for k in range(200)]
    assert got[0] == 1000.030
    assert all(abs(t - (1000.001 + k)) < 1e-6 for k, t in enumerate(got) if k > 0)
    assert clock.at(0.0, 2000.0) == 2000.0  # the decoder restarted and counts from zero
    # a counter that runs slow by 1 ms per second is followed
    late = [clock.at(k * 0.999, 2000.0 + k) - (2000.0 + k) for k in range(300)]
    assert min(late) > -0.07


def test_each_writer_has_its_own_spool_folder() -> None:
    names = {_spool_name(loader.LoadTarget(antenna_name=a)) for a in ("a", "b", "../b")}
    assert len(names) == 3 and not any("/" in n for n in names)
