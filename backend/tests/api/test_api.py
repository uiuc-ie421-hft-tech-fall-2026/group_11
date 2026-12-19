"""The database API (Phase 11). Tests marked by the ``dsn`` fixture need PostgreSQL
(ADSB_TEST_DSN); each makes its own database. Test aircraft are made up (DE0001, DE0002, SYN...)."""

from __future__ import annotations

import gzip
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo
from typer.testing import CliRunner

from adsb_trust.api.app import READ_ONLY, create_app
from adsb_trust.cli import app as cli_app
from adsb_trust.db import history, loader, migrate
from adsb_trust.schema.observation import Observation

T0 = datetime(2026, 12, 8, 21, 30, tzinfo=UTC).timestamp()
REGISTRY = (
    "DE0001;SYN-001;B738;00;BOEING 737-800;2016;SYNTHETIC AIR;\n"
    "DE0001;SYN-DUP;A320;00;;;;\n"  # a second entry for the same address: the first wins
    "DE0002;SYN-002;B738;00;BOEING 737-8H4;;;\n"
    "DE0003;;;00;;;;\n"
    "bad line\n"
)


@pytest.fixture
def empty_db() -> Iterator[str]:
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


@pytest.fixture
def dsn(empty_db: str) -> str:
    migrate.migrate(empty_db)
    return empty_db


def registry_file(tmp_path: Path) -> Path:
    path = tmp_path / "aircraft.csv.gz"
    with gzip.open(path, "wt") as f:
        f.write(REGISTRY)
    (tmp_path / "VERSION").write_text("tar1090-db csv test 2026-12-17\n")
    return path


def flight(antenna_offset_s: float, rssi: float) -> list[Observation]:
    """DE0001 flying east for 5 minutes: a position every second, a velocity 0.3 s after each,
    an identification and integrity once a minute. DE0002 has one position."""
    obs: list[Observation] = []
    for i in range(300):
        t = T0 + i + antenna_offset_s
        obs.append(
            Observation(
                v=1, id=0, t=t, src="beast", icao="de0001", kind="position", lat=41.98,
                lon=-87.9 + i * 0.001, alt_baro_ft=10_000 + 10 * i, rssi_dbfs=rssi,
            )
        )  # fmt: skip
        obs.append(
            Observation(
                v=1, id=0, t=t + 0.3, src="beast", icao="de0001", kind="velocity",
                gs_kt=250.0 + i, track_deg=90.0, vrate_fpm=600, rssi_dbfs=rssi,
            )
        )  # fmt: skip
        if i % 60 == 0:
            obs.append(
                Observation(
                    v=1, id=0, t=t + 0.5, src="beast", icao="de0001", kind="ident",
                    callsign="SYN001", category="A3", rssi_dbfs=rssi,
                )
            )  # fmt: skip
            obs.append(
                Observation(
                    v=1, id=0, t=t + 0.6, src="beast", icao="de0001", kind="status",
                    nac_p=9, sil=3, version=2, rssi_dbfs=rssi,
                )
            )  # fmt: skip
    obs.append(
        Observation(
            v=1, id=0, t=T0 + 10, src="beast", icao="de0002", kind="position", lat=41.9,
            lon=-87.8, on_ground=True,
        )
    )  # fmt: skip
    return obs


def load(dsn: str, tmp_path: Path) -> None:
    with psycopg.connect(dsn) as conn:
        for antenna, offset, rssi in (("rx1", 0.0, -20.0), ("rx2", 0.0001, -24.0)):
            target = loader.LoadTarget(
                site_name="test-site", receiver_name="box", antenna_name=antenna
            )
            loader.load_observations(conn, flight(offset, rssi), target)
        history.import_registry(conn, registry_file(tmp_path), "test", datetime.now(UTC))


@pytest.fixture
def client(dsn: str, tmp_path: Path) -> TestClient:
    load(dsn, tmp_path)
    return TestClient(create_app(dsn))


def test_range_and_trails(client: TestClient) -> None:
    rng = client.get("/api/range").json()
    assert rng["first"] == pytest.approx(T0) and rng["last"] == pytest.approx(T0 + 299.3, abs=0.01)

    body = client.get("/api/trails", params={"minutes": 5, "step": 30}).json()
    assert body["until"] == pytest.approx(rng["last"])
    (de1, de2) = body["trails"]
    assert de1["icao"] == "de0001" and de2["icao"] == "de0002"
    times = [p["t"] for p in de1["points"]]
    assert times == sorted(times) and 10 <= len(times) <= 11  # one per 30 s over 5 minutes
    assert de1["points"][-1]["lon"] == pytest.approx(-87.9 + 0.299)
    assert de2["points"] == [{"t": T0 + 10, "lat": 41.9, "lon": -87.8, "ground": True}]

    short = client.get("/api/trails", params={"minutes": 1, "step": 5}).json()["trails"]
    assert [t["icao"] for t in short] == ["de0001"]  # DE0002 is older than a minute
    old = client.get("/api/trails", params={"until": T0 - 3600}).json()
    assert old["trails"] == []


def test_aircraft_panel(client: TestClient) -> None:
    d = client.get("/api/aircraft/DE0001").json()
    assert d["icao"] == "de0001"
    assert (d["registration"], d["icao_type"], d["owner"], d["year"]) == (
        "SYN-001", "B738", "SYNTHETIC AIR", 2016,
    )  # fmt: skip
    assert d["model"] == "BOEING 737-800"  # the most common description of the type wins ties
    assert [c["callsign"] for c in d["callsigns"]] == ["SYN001"]
    latest = d["latest"]
    assert latest["position"]["alt_ft"] == 10_000 + 10 * 299
    assert latest["position"]["lon"] == pytest.approx(-87.9 + 0.299, abs=1e-6)  # not rounded
    assert latest["velocity"]["gs_kt"] == 549.0
    assert latest["identification"]["callsign"] == "SYN001"
    assert latest["integrity"] == {
        "t": pytest.approx(T0 + 240.6),
        "nac_p": 9,
        "sil": 3,
        "version": 2,
    }
    by_antenna = {a["antenna"]: a for a in d["antennas"]}
    assert set(by_antenna) == {"rx1", "rx2"}
    assert (
        by_antenna["rx1"]["avg_rssi_dbfs"] == -20.0 and by_antenna["rx2"]["avg_rssi_dbfs"] == -24.0
    )
    assert by_antenna["rx1"]["receptions"] == 610
    assert d["messages"] == 610  # the two antennas heard the same transmissions

    d2 = client.get("/api/aircraft/de0002").json()
    assert "owner" not in d2 and d2["latest"]["position"]["ground"] is True
    assert "velocity" not in d2["latest"]
    assert client.get("/api/aircraft/de0009").status_code == 404
    assert client.get("/api/aircraft/xyz").status_code == 422
    assert client.get("/api/aircraft/de0001", params={"hours": 0}).status_code == 422


def test_track_has_speed_from_the_nearest_velocity(client: TestClient) -> None:
    pts = client.get("/api/track/de0001", params={"minutes": 10}).json()["points"]
    assert len(pts) == 300
    assert pts[0]["gs_kt"] == 250.0 and pts[-1]["gs_kt"] == 549.0  # 0.3 s away, same aircraft
    assert pts[-1]["track_deg"] == 90.0 and pts[-1]["vrate_fpm"] == 600
    thinned = client.get("/api/track/de0001", params={"minutes": 10, "step": 60}).json()
    assert 5 <= len(thinned["points"]) <= 6
    assert client.get("/api/track/de0002").json()["points"][0]["ground"] is True
    assert "gs_kt" not in client.get("/api/track/de0002").json()["points"][0]


def test_predicted_path(client: TestClient) -> None:
    body = client.get("/api/predict/DE0001").json()
    assert body["method"] == "intent" and body["icao"] == "de0001"
    pts = body["points"]
    assert [p["h"] for p in pts] == list(range(5, 121, 5))
    start = body["from"]
    assert start["lon"] == pytest.approx(-87.9 + 0.299, abs=1e-6)
    assert "ground" not in start  # not sent by the test flight: left out
    # flying east at about 550 kt and speeding up: further east every step, same latitude
    lons = [p["lon"] for p in pts]
    assert all(b > a for a, b in zip([start["lon"], *lons], lons, strict=False))
    assert all(p["lat"] == pytest.approx(41.98, abs=1e-4) for p in pts)
    by_h = {p["h"]: p for p in pts}
    assert by_h[60]["typical_error_m"] == 103.0 and "typical_error_m" not in by_h[5]
    assert by_h[60]["alt_ft"] == pytest.approx(start["alt_ft"] + 600, abs=15)  # 600 ft/min
    assert "autopilot" not in body  # the test flight sends no target states

    short = client.get("/api/predict/de0001", params={"horizon": 30, "step": 20}).json()
    assert [p["h"] for p in short["points"]] == [10, 20, 30]

    stale = client.get("/api/predict/de0001", params={"until": T0 + 299 + 30}).json()
    assert stale["points"] == [] and "no position in the last 5 s" in stale["reason"]
    assert client.get("/api/predict/de0001", params={"until": T0 - 600}).status_code == 404
    assert client.get("/api/predict/de0009").status_code == 404
    assert client.get("/api/predict/xyz").status_code == 422
    assert client.get("/api/predict/de0001", params={"horizon": 5}).status_code == 422


def test_health_and_empty_database(dsn: str) -> None:
    c = TestClient(create_app(dsn))
    assert c.get("/api/health").json() == {"writers": []}
    assert c.get("/api/range").json() == {}
    assert c.get("/api/trails").json() == {"trails": []}
    assert c.get("/api/track/de0001").json() == {"icao": "de0001", "points": []}
    assert c.get("/api/aircraft/de0001").status_code == 404


def test_sessions_are_read_only(dsn: str) -> None:
    with psycopg.connect(dsn, options=READ_ONLY, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("INSERT INTO sites (name) VALUES ('x')")


def test_unmigrated_database_and_database_down(empty_db: str) -> None:
    r = TestClient(create_app(empty_db)).get("/api/range")
    assert r.status_code == 503 and "adsbt db migrate" in r.json()["error"]
    down = TestClient(create_app("postgresql://adsb:adsb@127.0.0.1:1/adsb"))
    r = down.get("/api/trails")
    assert r.status_code == 503 and "database unavailable" in r.json()["error"]


def test_import_command(dsn: str, tmp_path: Path) -> None:
    path = registry_file(tmp_path)
    res = CliRunner().invoke(cli_app, ["db", "import-aircraft-db", str(path), "--dsn", dsn])
    assert res.exit_code == 0, res.output
    assert "imported 3 aircraft (1 new types) from tar1090-db csv test 2026-12-17" in res.stdout
    res = CliRunner().invoke(cli_app, ["db", "import-aircraft-db", str(path), "--dsn", dsn])
    assert "imported 3 aircraft (0 new types)" in res.stdout  # replaced, not added twice
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT count(*) FROM aircraft_registry").fetchone() == (3,)


def test_import_command_errors(empty_db: str, tmp_path: Path) -> None:
    path = registry_file(tmp_path)
    res = CliRunner().invoke(cli_app, ["db", "import-aircraft-db", str(path), "--dsn", empty_db])
    assert res.exit_code == 2 and "adsbt db migrate" in res.stderr
    bad = "postgresql://adsb:adsb@127.0.0.1:1/adsb"
    res = CliRunner().invoke(cli_app, ["db", "import-aircraft-db", str(path), "--dsn", bad])
    assert res.exit_code == 2 and "could not connect" in res.stderr


def test_read_registry_plain_and_gz(tmp_path: Path) -> None:
    plain = tmp_path / "aircraft.csv"
    plain.write_text(REGISTRY)
    rows = list(history.read_registry(plain))
    assert rows[0] == ("de0001", "SYN-001", "B738", "BOEING 737-800", 2016, "SYNTHETIC AIR")
    assert rows[3] == ("de0003", None, None, None, None, None)
    assert len(rows) == 4 and list(history.read_registry(registry_file(tmp_path))) == rows


def test_serve_command(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: seen.update(kw, app=app))
    res = CliRunner().invoke(cli_app, ["api", "serve", "--port", "8123", "--dsn", "postgresql://x"])
    assert res.exit_code == 0 and "http://127.0.0.1:8123/api/" in res.stdout
    assert seen["port"] == 8123 and seen["app"].state.dsn == "postgresql://x"
