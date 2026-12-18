"""24/7 live Beast TCP -> PostgreSQL micro-batch writer with disk spool fallback.

A reader thread takes Beast frames from the decoder and hands batches to a writer thread, which
stores them (or spools them to disk while the database is down, and loads the spool later). Loading
a batch twice adds nothing (see ``loader``), so a spool left by a killed writer is loaded safely by
the next one.

The writer also keeps ``writer_status`` (one row per run, about once a second) and ``feed_gaps``
(migration 003). It knows up to when everything it received is stored or spooled
(``covered_until``); a quiet sky moves that forward, an outage does not. A gap runs from there to
the moment the feed is back: when the connection to the decoder was lost (reason ``feed``), and at
start, from where the last run of the same antenna and decoder got to (reason ``writer``).

Sources:
    PostgreSQL documentation, INSERT ... ON CONFLICT,
    https://www.postgresql.org/docs/16/sql-insert.html , read 2026-12-17.
    Python documentation, ``signal`` (SIGTERM handler in the main thread),
    https://docs.python.org/3/library/signal.html , read 2026-12-17.
"""

from __future__ import annotations

import json
import queue
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from adsb_trust.db.loader import (
    DEFAULT_MATCH_WINDOW_S,
    LoadTarget,
    TargetIds,
    ensure_hours,
    ensure_target_ids,
    load_batch,
)
from adsb_trust.db.migrate import resolve_dsn
from adsb_trust.ingest.beast import DEFAULT_CLOCK_HZ, BeastDecoder
from adsb_trust.recording.jsonl import encode_lines, read_observations
from adsb_trust.schema.observation import Observation


@dataclass(frozen=True)
class LiveWriterConfig:
    host: str = "127.0.0.1"
    port: int = 30005
    dsn: str | None = None
    target: LoadTarget = field(
        default_factory=lambda: LoadTarget(source_kind="beast-live", decoder_name="readsb")
    )
    batch_size: int = 500
    flush_interval_s: float = 0.5
    max_queue_batches: int = 200
    spool_dir: Path | None = None
    reconnect_base_s: float = 0.5
    reconnect_max_s: float = 15.0
    clock_hz: float = DEFAULT_CLOCK_HZ
    surface_ref: tuple[float, float] | None = None  # within 45 NM of aircraft on the ground
    match_window_s: float = DEFAULT_MATCH_WINDOW_S
    hours_ahead: int = 2  # partitions made before they are needed
    status_interval_s: float = 1.0  # how often writer_status is refreshed
    connect_timeout_s: int = 5  # database connect timeout, so a stop never hangs on it
    stop_timeout_s: float = 30.0  # time to finish the batch being stored before spooling the rest


@dataclass
class WriterHealth:
    msgs_received: int = 0
    msgs_written: int = 0
    batches_written: int = 0
    spooled_batches: int = 0
    db_errors: int = 0
    tcp_reconnects: int = 0
    last_flush_lag_ms: float | None = None
    gaps_recorded: int = 0


@dataclass(frozen=True)
class _Batch:
    obs: list[Observation]
    upto: float  # every frame received before this wall-clock time is in obs or an earlier batch


@dataclass(frozen=True)
class _Gap:
    start: float
    end: float
    reason: str  # 'feed' or 'writer'


_STATUS_SQL = """
    INSERT INTO writer_status (
        session_id, antenna_id, decoder_id, source, started_at, heartbeat_at, stopped_at,
        feed_up, covered_until, msgs_received, msgs_written, queue_batches, spool_batches,
        db_errors, tcp_reconnects, last_flush_ms
    )
    VALUES (
        %(session)s, %(antenna)s, %(decoder)s, %(source)s, %(started)s, %(now)s, %(stopped)s,
        %(feed_up)s, %(covered)s, %(received)s, %(written)s, %(queue)s, %(spool)s,
        %(errors)s, %(reconnects)s, %(flush_ms)s
    )
    ON CONFLICT (session_id) DO UPDATE SET
        heartbeat_at = EXCLUDED.heartbeat_at,
        stopped_at = EXCLUDED.stopped_at,
        feed_up = EXCLUDED.feed_up,
        covered_until = GREATEST(writer_status.covered_until, EXCLUDED.covered_until),
        msgs_received = EXCLUDED.msgs_received,
        msgs_written = EXCLUDED.msgs_written,
        queue_batches = EXCLUDED.queue_batches,
        spool_batches = EXCLUDED.spool_batches,
        db_errors = EXCLUDED.db_errors,
        tcp_reconnects = EXCLUDED.tcp_reconnects,
        last_flush_ms = EXCLUDED.last_flush_ms
"""

_GAP_SQL = """
    INSERT INTO feed_gaps (antenna_id, decoder_id, session_id, gap_start, gap_end, reason)
    VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (antenna_id, decoder_id, gap_start) DO NOTHING
"""

# Where the last earlier run of this antenna and decoder got to.
_PREVIOUS_SQL = """
    SELECT max(covered_until) FROM writer_status
    WHERE antenna_id = %s AND decoder_id = %s AND session_id <> %s
"""


def _ts(epoch_s: float) -> datetime:
    return datetime.fromtimestamp(epoch_s, tz=UTC)


class LiveBeastWriter:
    """Reads Beast frames from TCP and writes micro-batches to PostgreSQL."""

    def __init__(self, cfg: LiveWriterConfig) -> None:
        self.cfg = cfg
        self.health = WriterHealth()
        self._stop = threading.Event()
        self._queue: queue.Queue[_Batch | _Gap] = queue.Queue(maxsize=cfg.max_queue_batches)
        self._spool_seq = 0
        self._spool_lock = threading.Lock()
        self._conn: psycopg.Connection[tuple[object, ...]] | None = None
        self._ids: TargetIds | None = None
        self._ahead: datetime | None = None  # hour for which partitions were last made
        self._started = time.time()
        self._feed_up = False
        self._first_connected: float | None = None  # first frame source connection of this run
        self._covered: float | None = None
        self._gaps: list[_Gap] = []  # waiting for the database
        self._restart_checked = False
        self._last_status = 0.0

    def stop(self) -> None:
        self._stop.set()

    # spool -------------------------------------------------------------------------------

    def _spool_path(self, kind: str) -> Path:
        assert self.cfg.spool_dir is not None
        self.cfg.spool_dir.mkdir(parents=True, exist_ok=True)
        with self._spool_lock:
            self._spool_seq += 1
            seq = self._spool_seq
        # wall-clock name only for ordering; contents carry their own times
        return self.cfg.spool_dir / f"{kind}-{int(time.time() * 1000)}-{seq:06d}.jsonl"

    def _spool_batch(self, batch: list[Observation]) -> None:
        if self.cfg.spool_dir is None or not batch:
            return
        path = self._spool_path("spool")
        path.write_bytes(encode_lines((o.to_json_dict() for o in batch), gz=False))
        self.health.spooled_batches += 1

    def _spool_gaps(self) -> None:
        if self.cfg.spool_dir is None or not self._gaps:
            return
        path = self._spool_path("gaps")
        lines = (
            json.dumps({"start": g.start, "end": g.end, "reason": g.reason}) + "\n"
            for g in self._gaps
        )
        path.write_text("".join(lines), "utf-8")
        self._gaps = []

    def _spool_count(self) -> int:
        if self.cfg.spool_dir is None or not self.cfg.spool_dir.exists():
            return 0
        return sum(1 for _ in self.cfg.spool_dir.glob("spool-*.jsonl"))

    def _enqueue(self, item: _Batch | _Gap) -> None:
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            if isinstance(item, _Batch):
                self._spool_batch(item.obs)
            else:
                self._gaps.append(item)  # read by the writer thread at its next status

    # database ----------------------------------------------------------------------------

    def _ensure_db(self) -> tuple[psycopg.Connection[tuple[object, ...]], TargetIds]:
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(
                resolve_dsn(self.cfg.dsn), connect_timeout=self.cfg.connect_timeout_s
            )
            if self._ids is None:  # one capture session per run, also across reconnects
                with self._conn.transaction():
                    self._ids = ensure_target_ids(
                        self._conn, self.cfg.target, started_at=_ts(self._started)
                    )
        assert self._ids is not None
        return self._conn, self._ids

    def _load(self, batch: list[Observation]) -> int:
        conn, ids = self._ensure_db()
        hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        if self._ahead != hour:
            ensure_hours(conn, [hour + timedelta(hours=h) for h in range(self.cfg.hours_ahead + 1)])
            self._ahead = hour
        stats = load_batch(conn, batch, ids, match_window_s=self.cfg.match_window_s)
        return stats.observations_in

    def _db_failed(self, exc: Exception) -> None:
        """Count a failed database call and start over with a new connection. If our site,
        antenna or session rows are gone (deleted or truncated while we ran), also forget their
        ids, so they are made again with a new capture session instead of failing forever."""
        self.health.db_errors += 1
        if isinstance(exc, psycopg.errors.ForeignKeyViolation):
            self._ids = None
        self._close_db()

    def _close_db(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def _write_with_retry(self, batch: list[Observation]) -> bool:
        t0 = time.monotonic()
        try:
            self.health.msgs_written += self._load(batch)
            self.health.batches_written += 1
            self.health.last_flush_lag_ms = round((time.monotonic() - t0) * 1000.0, 2)
            return True
        except Exception as e:
            self._db_failed(e)
            self._spool_batch(batch)
            return False

    def _drain_spool(self) -> None:
        if self.cfg.spool_dir is None or not self.cfg.spool_dir.exists():
            return
        for path in sorted(self.cfg.spool_dir.glob("gaps-*.jsonl")):
            lines = path.read_text("utf-8").splitlines()
            self._gaps.extend(
                _Gap(float(d["start"]), float(d["end"]), str(d["reason"]))
                for d in map(json.loads, filter(None, lines))
            )
            path.unlink(missing_ok=True)
        for path in sorted(self.cfg.spool_dir.glob("spool-*.jsonl")):
            if self._stop.is_set():
                return  # the next run loads the rest
            batch = list(read_observations(path))
            if not batch:
                path.unlink(missing_ok=True)
                continue
            try:
                self.health.msgs_written += self._load(batch)
                self.health.batches_written += 1
                path.unlink(missing_ok=True)
            except Exception as e:
                self._db_failed(e)
                return

    def _check_restart_gap(self) -> None:
        """Once per run: the time between the last run of this antenna and this one is a gap."""
        if self._restart_checked or self._first_connected is None:
            return
        conn, ids = self._ensure_db()
        with conn.transaction():
            row = conn.execute(
                _PREVIOUS_SQL, (ids.antenna_id, ids.decoder_id, ids.session_id)
            ).fetchone()
        self._restart_checked = True
        before = row[0] if row is not None else None
        if isinstance(before, datetime) and before.timestamp() < self._first_connected:
            self._gaps.append(_Gap(before.timestamp(), self._first_connected, "writer"))

    def _write_status(self, *, stopped: bool = False) -> None:
        """Record gaps and refresh this run's writer_status row (needs the database)."""
        conn, ids = self._ensure_db()
        now = time.time()
        with conn.transaction():
            for g in self._gaps:
                cur = conn.execute(
                    _GAP_SQL,
                    (ids.antenna_id, ids.decoder_id, ids.session_id, _ts(g.start), _ts(g.end),
                     g.reason),
                )  # fmt: skip
                self.health.gaps_recorded += max(cur.rowcount, 0)
            conn.execute(
                _STATUS_SQL,
                {
                    "session": ids.session_id,
                    "antenna": ids.antenna_id,
                    "decoder": ids.decoder_id,
                    "source": f"{self.cfg.host}:{self.cfg.port}",
                    "started": _ts(self._started),
                    "now": _ts(now),
                    "stopped": _ts(now) if stopped else None,
                    "feed_up": self._feed_up and not stopped,
                    "covered": None if self._covered is None else _ts(self._covered),
                    "received": self.health.msgs_received,
                    "written": self.health.msgs_written,
                    "queue": self._queue.qsize(),
                    "spool": self._spool_count(),
                    "errors": self.health.db_errors,
                    "reconnects": self.health.tcp_reconnects,
                    "flush_ms": self.health.last_flush_lag_ms,
                },
            )
            if stopped:
                conn.execute(
                    "UPDATE capture_sessions SET ended_at = %s WHERE session_id = %s",
                    (_ts(now), ids.session_id),
                )
        self._gaps = []
        self._last_status = time.monotonic()

    def _housekeeping(self, *, force: bool = False) -> None:
        if not force and time.monotonic() - self._last_status < self.cfg.status_interval_s:
            return
        try:
            self._check_restart_gap()
            self._write_status()
        except Exception as e:
            self._db_failed(e)
            self._last_status = time.monotonic()  # try again at the next interval

    # threads -----------------------------------------------------------------------------

    def _reader_loop(self) -> None:
        backoff = self.cfg.reconnect_base_s
        lost_at: float | None = None  # when the connection was lost, until it is back

        while not self._stop.is_set():
            try:
                with socket.create_connection((self.cfg.host, self.cfg.port), timeout=1.0) as sock:
                    # A new decoder for every connection: a restarted decoder starts its counter
                    # again, and bytes left from the old connection are not a frame.
                    decoder = BeastDecoder(
                        clock_hz=self.cfg.clock_hz,
                        use_wall_clock=True,
                        surface_ref=self.cfg.surface_ref,
                    )
                    now = time.time()
                    if self._first_connected is None:
                        self._first_connected = now
                    if lost_at is not None:
                        self._enqueue(_Gap(lost_at, now, "feed"))
                        lost_at = None
                    self._feed_up = True
                    sock.settimeout(0.25)
                    backoff = self.cfg.reconnect_base_s
                    pending: list[Observation] = []
                    last_flush = time.monotonic()
                    while not self._stop.is_set():
                        try:
                            chunk = sock.recv(65536)
                            if not chunk:
                                raise ConnectionResetError("decoder closed the connection")
                            obs_list = decoder.feed(chunk)
                            if obs_list:
                                self.health.msgs_received += len(obs_list)
                                pending.extend(obs_list)
                        except TimeoutError:
                            pass
                        except OSError:
                            lost_at = time.time()
                            self._feed_up = False
                            self._enqueue(_Batch(pending, lost_at))
                            raise
                        mono = time.monotonic()
                        if (
                            len(pending) >= self.cfg.batch_size
                            or mono - last_flush >= self.cfg.flush_interval_s
                        ):
                            # also when empty: says that nothing came until now
                            self._enqueue(_Batch(pending, time.time()))
                            pending = []
                            last_flush = mono
                    self._enqueue(_Batch(pending, time.time()))
            except OSError:
                self._feed_up = False
                if self._stop.is_set():
                    break
                self.health.tcp_reconnects += 1
                self._stop.wait(backoff)
                backoff = min(backoff * 2, self.cfg.reconnect_max_s)
        self._feed_up = False

    def _handle(self, item: _Batch | _Gap) -> bool:
        if isinstance(item, _Gap):
            self._gaps.append(item)
            return True
        ok = True
        if item.obs:
            ok = self._write_with_retry(item.obs)
            if not ok and self.cfg.spool_dir is None and self._covered is not None:
                # no spool folder: the batch is lost, and that is a gap
                self._gaps.append(_Gap(self._covered, item.upto, "writer"))
        self._covered = item.upto  # stored, spooled to disk, or recorded as a gap
        return ok

    def _writer_loop(self) -> None:
        backoff = self.cfg.reconnect_base_s
        while not self._stop.is_set() or not self._queue.empty():
            self._drain_spool()
            self._housekeeping()
            try:
                item = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if self._handle(item):
                backoff = self.cfg.reconnect_base_s
            else:
                self._stop.wait(backoff)
                backoff = min(backoff * 2, self.cfg.reconnect_max_s)
        self._drain_spool()
        self._finish()

    def _finish(self) -> None:
        """Last status row; gaps that cannot be stored now wait in the spool folder."""
        try:
            self._check_restart_gap()
            self._write_status(stopped=True)
        except Exception as e:
            self._db_failed(e)
            self._spool_gaps()
        self._close_db()

    def _spool_rest(self) -> None:
        """After a stop that took too long: keep what is still in memory on disk."""
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, _Batch):
                self._spool_batch(item.obs)
            else:
                self._gaps.append(item)
        self._spool_gaps()

    def run(
        self,
        *,
        duration_s: float | None = None,
        on_status: Callable[[WriterHealth], None] | None = None,
        status_interval_s: float = 2.0,
    ) -> WriterHealth:
        """Run reader and writer threads until ``stop()`` or ``duration_s`` elapses.

        On Ctrl-C (or ``stop()``, e.g. from a SIGTERM handler) the writer stores what it has;
        whatever is still in memory after ``stop_timeout_s`` goes to the spool folder.
        """
        reader = threading.Thread(target=self._reader_loop, daemon=True)
        writer = threading.Thread(target=self._writer_loop, daemon=True)
        reader.start()
        writer.start()
        deadline = time.monotonic() + duration_s if duration_s is not None else None
        last_status = time.monotonic()
        try:
            while reader.is_alive() or writer.is_alive():
                if deadline is not None and time.monotonic() >= deadline:
                    self.stop()
                if self._stop.is_set():
                    break
                if on_status is not None and time.monotonic() - last_status >= status_interval_s:
                    on_status(self.health)
                    last_status = time.monotonic()
                reader.join(timeout=0.2)
                writer.join(timeout=0.2)
        except KeyboardInterrupt:
            self.stop()
        self.stop()
        reader.join(timeout=2.0)
        writer.join(timeout=self.cfg.stop_timeout_s)
        if writer.is_alive():
            self._spool_rest()
        return self.health

    def health_json(self) -> str:
        return json.dumps(
            {
                "msgs_received": self.health.msgs_received,
                "msgs_written": self.health.msgs_written,
                "batches_written": self.health.batches_written,
                "spooled_batches": self.health.spooled_batches,
                "db_errors": self.health.db_errors,
                "tcp_reconnects": self.health.tcp_reconnects,
                "last_flush_lag_ms": self.health.last_flush_lag_ms,
                "gaps_recorded": self.health.gaps_recorded,
                "queue_depth": self._queue.qsize(),
            }
        )
