"""``adsbt predict eval`` (Phase 15). Tests that load data need PostgreSQL (ADSB_TEST_DSN) and use
their own database. The aircraft are made up (DE0001, DE0002)."""

from __future__ import annotations

import json
from pathlib import Path

import psycopg
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.db import loader, migrate
from adsb_trust.predict import data
from adsb_trust.predict.data import load_segments, target
from adsb_trust.predict.track import level_ft
from adsb_trust.schema.observation import Observation

from .helpers import T0, fly

runner = CliRunner()


def observations() -> list[Observation]:
    obs: list[Observation] = []
    for icao, turn in (("de0001", 0.0), ("de0002", 3.0)):
        fixes, vels = fly(icao=icao, seconds=300, turn_deg_s=turn, vrate_fpm=-640)
        for f in fixes:
            obs.append(
                Observation(
                    v=1, id=0, t=f.t, src="beast", icao=icao, kind="position", lat=f.lat,
                    lon=f.lon, alt_baro_ft=round(f.alt_ft or 0), on_ground=False,
                )
            )  # fmt: skip
        for v in vels:
            obs.append(
                Observation(
                    v=1, id=0, t=v.t, src="beast", icao=icao, kind="velocity", gs_kt=v.gs_kt,
                    track_deg=v.track_deg, vrate_fpm=round(v.vrate_fpm or 0),
                )
            )  # fmt: skip
    # the type code 29 example from Sun, "The 1090 Megahertz Riddle" (selected 16992 ft)
    obs.append(
        Observation(
            v=1, id=0, t=T0 + 10, src="beast", icao="a05629", kind="status", df=17, tc=29,
            crc_ok=True, raw="8da05629ea21485cbf3f8cadaeeb",
        )
    )  # fmt: skip
    obs.sort(key=lambda o: o.t)
    return obs


@pytest.fixture
def dsn(scratch_dsn: str) -> str:
    migrate.migrate(scratch_dsn)
    with psycopg.connect(scratch_dsn) as conn:
        target = loader.LoadTarget(site_name="test-site", receiver_name="box", antenna_name="rx1")
        loader.load_observations(conn, observations(), target)
    return scratch_dsn


def test_eval_on_the_database(dsn: str, tmp_path: Path) -> None:
    res = runner.invoke(app, ["predict", "eval", "--dsn", dsn, "--out", str(tmp_path)])
    assert res.exit_code == 0, res.output
    assert "2 aircraft, 2 segments" in res.output
    assert "| 120 | turning | turn_rate |" in res.output
    data = json.loads((tmp_path / "report.json").read_text())
    rows = {(r["method"], r["horizon"], r["phase"]): r for r in data["rows"]}
    assert rows[("turn_rate", 60.0, "turning")]["p50_m"] < 10
    assert rows[("dead_reckoning", 60.0, "turning")]["p50_m"] > 500
    assert rows[("dead_reckoning", 60.0, "descent")]["p50_m"] < 10
    assert (tmp_path / "report.md").read_text().startswith("| horizon (s) |")

    again = tmp_path / "again"
    until = str(data["window"]["until"])
    args = ["predict", "eval", "--dsn", dsn, "--until", until, "--out", str(again)]
    assert runner.invoke(app, args).exit_code == 0
    assert (again / "report.json").read_text() == (tmp_path / "report.json").read_text()

    short = runner.invoke(
        app,
        [
            "predict",
            "eval",
            "--dsn",
            dsn,
            "--methods",
            "kalman",
            "--horizons",
            "30",
            "--no-phases",
            "--every",
            "30",
            "--until",
            "2026-12-17T23:31:41",
        ],
    )  # fmt: skip  (T0 + 301 s, no time zone: UTC)
    assert short.exit_code == 0, short.output
    assert "turning" not in short.output and "| 30 | all | kalman |" in short.output


def test_positions_and_velocities_stay_apart(dsn: str) -> None:
    from datetime import UTC, datetime

    with psycopg.connect(dsn) as conn:
        segs = load_segments(
            conn, datetime.fromtimestamp(T0, UTC), datetime.fromtimestamp(T0 + 60, UTC)
        )
    assert [s.icao for s in segs] == ["de0001", "de0002"]
    assert len(segs[0].fixes) == 120 and len(segs[0].vels) == 119  # [T0, T0 + 60)
    assert segs[0].vels[0].t == pytest.approx(T0 + 0.25, abs=1e-3)
    assert segs[0].targets == []  # synthetic observations carry no raw message
    with psycopg.connect(dsn) as conn:
        rows = list(
            conn.execute(
                data._TARGETS_SQL.format(only=""),
                {
                    "since": datetime.fromtimestamp(T0, UTC),
                    "until": datetime.fromtimestamp(T0 + 60, UTC),
                },
            )
        )
    assert [(r[0], r[2]) for r in rows] == [("a05629", 16992)]  # read, but it has no positions


def test_empty_database(scratch_dsn: str) -> None:
    migrate.migrate(scratch_dsn)
    res = runner.invoke(app, ["predict", "eval", "--dsn", scratch_dsn])
    assert res.exit_code == 1 and "no receptions yet" in res.output
    res = runner.invoke(app, ["predict", "eval", "--dsn", scratch_dsn, "--until", str(T0)])
    assert res.exit_code == 0 and "no cases" in res.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--methods", "crystal_ball"], "unknown method"),
        (["--methods", ","], "unknown method"),
        (["--horizons", "ten"], "not a list of numbers"),
        (["--horizons", "0,30"], "positive numbers"),
        (["--until", "yesterday"], "not a time"),
    ],
)
def test_bad_options(args: list[str], message: str) -> None:
    res = runner.invoke(app, ["predict", "eval", *args])
    assert res.exit_code == 2 and message in res.output


def test_database_down() -> None:
    dsn = "postgresql://nobody@127.0.0.1:1/none"
    res = runner.invoke(app, ["predict", "eval", "--dsn", dsn, "--until", str(T0)])
    assert res.exit_code == 1 and "cannot reach the database" in res.output


def test_help() -> None:
    res = runner.invoke(app, ["predict"])
    assert "eval" in res.output


def test_target_from_the_raw_message() -> None:
    # the type code 29 example in Sun, "The 1090 Megahertz Riddle": 16992 ft, 1012.8 hPa
    raw = bytes.fromhex("8DA05629EA21485CBF3F8CADAEEB")
    tgt = target(T0, 16992, 66.8, raw)
    assert tgt.alt_ft == pytest.approx(level_ft(16992, 1012.8))
    assert tgt.alt_ft == pytest.approx(17_000 + 12.4, abs=0.5)
    assert tgt.heading_deg == pytest.approx(66.8)
    assert target(T0, 16992, None, None).alt_ft == 17_000  # no raw message: no correction
    assert target(T0, 0, None, raw).alt_ft is None  # 0: no selected altitude sent
    assert target(T0, None, 10.0, raw).alt_ft is None
    assert target(T0, 5000, 0.0, raw).heading_deg is None  # 0: "not set" (see data.target)
    position = bytes.fromhex("8D40621D58C382D690C8AC2863A7")  # no altimeter setting in it
    assert target(T0, 5000, None, position).alt_ft == 5000
