"""The database API the globe reads (Phase 11): ``adsbt api serve``.

Every request opens its own read-only session (``default_transaction_read_only``), so the API
cannot change the database. Times are seconds since 1970. ``until`` defaults to the newest stored
reception, so trails also work on a recording loaded long ago with ``adsbt db load``.

    GET /api/range                            oldest and newest stored time
    GET /api/trails?minutes=5&step=5          recent positions of every aircraft
    GET /api/aircraft/{icao}?hours=24         what the click panel shows
    GET /api/track/{icao}?minutes=60&step=0   one aircraft's path, with speed and track
    GET /api/predict/{icao}?horizon=120&step=5  predicted path (``predict.forecast``)
    GET /api/health                           live writers (``adsbt db health``)

Sources:
    FastAPI 0.168.3 (https://fastapi.tiangolo.com): path operations, ``Query`` validation,
    dependencies with ``yield``, exception handlers; read 2026-12-17.
    PostgreSQL 16 ``default_transaction_read_only``
    (https://www.postgresql.org/docs/16/runtime-config-client.html), read 2026-12-17.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from adsb_trust.db import health, history
from adsb_trust.db.migrate import resolve_dsn
from adsb_trust.predict.data import load_segments
from adsb_trust.predict.forecast import forecast

# history the prediction needs: the turn and speed trends look back 20 s, targets 10 s
PREDICT_LOOKBACK = timedelta(seconds=60)

ICAO_RE = re.compile(r"^[0-9a-fA-F]{6}$")
READ_ONLY = "-c default_transaction_read_only=on"


class DatabaseDown(Exception):
    pass


def _conn(request: Request) -> Iterator[psycopg.Connection[Any]]:
    """A read-only session for one request."""
    try:
        c = psycopg.connect(
            request.app.state.dsn, options=READ_ONLY, autocommit=True, connect_timeout=5
        )
    except psycopg.OperationalError as e:
        raise DatabaseDown(str(e)) from e
    with c:
        yield c


# module level: FastAPI resolves the (postponed) annotations by name in this module
Conn = Annotated[psycopg.Connection[Any], Depends(_conn)]


def create_app(dsn: str | None = None) -> FastAPI:
    app = FastAPI(
        title="ADS-B database API (Group 11)", docs_url="/api/docs", openapi_url="/api/openapi.json"
    )
    app.state.dsn = resolve_dsn(dsn)

    @app.exception_handler(DatabaseDown)
    def _down(_req: Request, exc: DatabaseDown) -> JSONResponse:
        return JSONResponse(status_code=503, content={"error": f"database unavailable: {exc}"})

    @app.exception_handler(psycopg.errors.UndefinedTable)
    def _old(_req: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=503, content={"error": "database schema is old: run `adsbt db migrate`"}
        )

    def resolve_until(c: psycopg.Connection[Any], until: float | None) -> datetime | None:
        if until is not None:
            return datetime.fromtimestamp(until, tz=UTC)
        rng = history.data_range(c)
        return None if rng is None else rng[1]

    def check_icao(icao: str) -> str:
        if not ICAO_RE.match(icao):
            raise HTTPException(422, "icao must be 6 hexadecimal digits")
        return icao.lower()

    @app.get("/api/range")
    def get_range(c: Conn) -> dict[str, Any]:
        rng = history.data_range(c)
        if rng is None:
            return {}
        return {"first": rng[0].timestamp(), "last": rng[1].timestamp()}

    @app.get("/api/trails")
    def get_trails(
        c: Conn,
        minutes: Annotated[float, Query(gt=0, le=180)] = 5,
        step: Annotated[float, Query(ge=1, le=600)] = 5,
        until: Annotated[float | None, Query(description="seconds since 1970")] = None,
    ) -> dict[str, Any]:
        end = resolve_until(c, until)
        if end is None:
            return {"trails": []}
        return {"until": end.timestamp(), "trails": history.trails(c, end, minutes, step)}

    @app.get("/api/aircraft/{icao}")
    def get_aircraft(
        icao: str,
        c: Conn,
        hours: Annotated[float, Query(gt=0, le=24 * 7)] = 24,
        until: Annotated[float | None, Query()] = None,
    ) -> dict[str, Any]:
        icao = check_icao(icao)
        end = resolve_until(c, until)
        detail = None if end is None else history.aircraft_detail(c, icao, end, hours)
        if detail is None:
            raise HTTPException(404, f"no stored messages from {icao}")
        return detail

    @app.get("/api/track/{icao}")
    def get_track(
        icao: str,
        c: Conn,
        minutes: Annotated[float, Query(gt=0, le=24 * 60)] = 60,
        step: Annotated[float, Query(ge=0, le=600)] = 0,
        until: Annotated[float | None, Query()] = None,
    ) -> dict[str, Any]:
        icao = check_icao(icao)
        end = resolve_until(c, until)
        if end is None:
            return {"icao": icao, "points": []}
        # include the newest position itself (the track query's end is exclusive)
        stop = end + timedelta(microseconds=1)
        points = history.track(c, icao, end - timedelta(minutes=minutes), stop, step)
        return {"icao": icao, "until": end.timestamp(), "points": points}

    @app.get("/api/predict/{icao}")
    def get_predict(
        icao: str,
        c: Conn,
        horizon: Annotated[int, Query(ge=10, le=300)] = 120,
        step: Annotated[int, Query(ge=1, le=60)] = 5,
        until: Annotated[float | None, Query()] = None,
    ) -> dict[str, Any]:
        icao = check_icao(icao)
        end = resolve_until(c, until)
        segs = (
            []
            if end is None
            else load_segments(c, end - PREDICT_LOOKBACK, end + timedelta(microseconds=1), icao)
        )
        if end is None or not segs:
            raise HTTPException(404, f"no positions from {icao} in the last minute")
        return forecast(segs[-1], end.timestamp(), horizon, step)

    @app.get("/api/health")
    def get_health(c: Conn) -> dict[str, Any]:
        rows = health.writer_health(c, datetime.now(UTC))
        result: dict[str, Any] = json.loads(health.report_json(rows, None))
        return result

    return app
