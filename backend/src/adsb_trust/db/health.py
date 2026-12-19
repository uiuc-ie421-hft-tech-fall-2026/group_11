"""Health of the live pipeline, from what the writers store (``writer_status``, ``feed_gaps``,
``receptions``) and readsb's ``stats.json``.

One line per antenna and decoder, for its latest writer run:

- state: ``running``, ``stopped`` (it said so) or ``silent`` (no status for ``stale_s``: killed or
  cut off from the database),
- feed: whether the writer is connected to the decoder,
- messages per second over the last ``window_s``, counted in ``receptions``,
- database lag: how far behind ``covered_until`` is (data received but not yet stored or spooled),
  with the batches waiting in memory and in the spool folder,
- gaps in the last 24 hours (count and total length).

Sources:
    readsb (wiedehopf) ``stats.json`` written with ``--write-json``: ``last1min.local``
    ``samples_dropped`` and ``samples_lost``, https://github.com/wiedehopf/readsb , read from
    readsb 3.16.22 output on 2026-12-17.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg

_WRITERS_SQL = """
    SELECT DISTINCT ON (w.antenna_id, w.decoder_id)
        s.name, r.name, a.name, d.name, w.session_id, w.antenna_id, w.decoder_id, w.source,
        w.started_at, w.heartbeat_at, w.stopped_at, w.feed_up, w.covered_until,
        w.msgs_received, w.msgs_written, w.queue_batches, w.spool_batches,
        w.db_errors, w.tcp_reconnects, w.last_flush_ms
    FROM writer_status w
    JOIN antennas a ON a.antenna_id = w.antenna_id
    JOIN receivers r ON r.receiver_id = a.receiver_id
    JOIN sites s ON s.site_id = r.site_id
    JOIN decoders d ON d.decoder_id = w.decoder_id
    ORDER BY w.antenna_id, w.decoder_id, w.started_at DESC
"""

_RATE_SQL = """
    SELECT count(*) FROM receptions
    WHERE antenna_id = %s AND decoder_id = %s AND t > %s AND t <= %s
"""

_GAPS_SQL = """
    SELECT count(*), COALESCE(sum(EXTRACT(EPOCH FROM (gap_end - gap_start))), 0)
    FROM feed_gaps
    WHERE antenna_id = %s AND decoder_id = %s AND gap_end > %s
"""


@dataclass(frozen=True)
class WriterHealthRow:
    site: str
    receiver: str
    antenna: str
    decoder: str
    session_id: int
    source: str
    state: str  # running | stopped | silent
    feed_up: bool
    msgs_per_s: float
    lag_s: float | None  # only while running
    queue_batches: int
    spool_batches: int
    msgs_received: int
    msgs_written: int
    db_errors: int
    tcp_reconnects: int
    gaps_24h: int
    gap_s_24h: float
    heartbeat_age_s: float


def writer_health(
    conn: psycopg.Connection[tuple[Any, ...]],
    now: datetime,
    *,
    window_s: float = 60.0,
    stale_s: float = 5.0,
) -> list[WriterHealthRow]:
    """The latest writer run of every antenna and decoder, as seen at ``now``."""
    rows = conn.execute(_WRITERS_SQL).fetchall()
    out: list[WriterHealthRow] = []
    for row in rows:
        (site, receiver, antenna, decoder, session_id, antenna_id, decoder_id, source,
         _started, heartbeat, stopped, feed_up, covered, received, written, queue_n, spool_n,
         errors, reconnects, _flush_ms) = row  # fmt: skip
        age = (now - heartbeat).total_seconds()
        state = "stopped" if stopped is not None else ("silent" if age > stale_s else "running")
        count_row = conn.execute(
            _RATE_SQL, (antenna_id, decoder_id, now - timedelta(seconds=window_s), now)
        ).fetchone()
        gap_row = conn.execute(
            _GAPS_SQL, (antenna_id, decoder_id, now - timedelta(hours=24))
        ).fetchone()
        lag = None
        if state == "running" and covered is not None:
            lag = round(max((now - covered).total_seconds(), 0.0), 3)
        out.append(
            WriterHealthRow(
                site=site,
                receiver=receiver,
                antenna=antenna,
                decoder=decoder,
                session_id=int(session_id),
                source=source,
                state=state,
                feed_up=bool(feed_up) and state == "running",
                msgs_per_s=round(int(count_row[0]) / window_s, 1) if count_row else 0.0,
                lag_s=lag,
                queue_batches=int(queue_n),
                spool_batches=int(spool_n),
                msgs_received=int(received),
                msgs_written=int(written),
                db_errors=int(errors),
                tcp_reconnects=int(reconnects),
                gaps_24h=int(gap_row[0]) if gap_row else 0,
                gap_s_24h=round(float(gap_row[1]), 1) if gap_row else 0.0,
                heartbeat_age_s=round(age, 1),
            )
        )
    return out


def readsb_samples(json_dir: Path) -> dict[str, int] | None:
    """Samples readsb dropped or lost in the last minute (``None`` if it wrote no stats)."""
    try:
        stats = json.loads((json_dir / "stats.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    local = stats.get("last1min", {}).get("local")
    if not isinstance(local, dict):
        return None
    return {
        k: int(local[k])
        for k in ("samples_processed", "samples_dropped", "samples_lost")
        if isinstance(local.get(k), int)
    }


def format_report(rows: list[WriterHealthRow], samples: dict[str, int] | None) -> str:
    """The table ``adsbt db health`` prints."""
    lines = [
        f"{'receiver/antenna':<22} {'decoder':<12} {'state':<8} {'feed':<5} {'msg/s':>7} "
        f"{'lag s':>6} {'queue':>5} {'spool':>5} {'errors':>6} {'gaps 24h':>12}"
    ]
    for r in rows:
        lag = "-" if r.lag_s is None else f"{r.lag_s:.1f}"
        feed = ("up" if r.feed_up else "down") if r.state == "running" else "-"
        gaps = f"{r.gaps_24h} ({r.gap_s_24h:g} s)"
        lines.append(
            f"{r.receiver + '/' + r.antenna:<22} {r.decoder:<12} {r.state:<8} {feed:<5} "
            f"{r.msgs_per_s:>7.1f} {lag:>6} {r.queue_batches:>5} {r.spool_batches:>5} "
            f"{r.db_errors:>6} {gaps:>12}"
        )
    if not rows:
        lines.append("no writer has run yet (adsbt db write)")
    if samples is not None:
        lines.append(
            "readsb, last minute: "
            + ", ".join(f"{k.removeprefix('samples_')}={v}" for k, v in samples.items())
        )
    return "\n".join(lines)


def report_json(rows: list[WriterHealthRow], samples: dict[str, int] | None) -> str:
    # unknown values are left out (CONVENTIONS.md)
    writers = [{k: v for k, v in asdict(r).items() if v is not None} for r in rows]
    data: dict[str, Any] = {"writers": writers}
    if samples is not None:
        data["readsb_samples_last1min"] = samples
    return json.dumps(data, sort_keys=True)
