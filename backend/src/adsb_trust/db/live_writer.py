"""24/7 live Beast TCP -> PostgreSQL micro-batch writer with disk spool fallback."""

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


@dataclass
class WriterHealth:
    msgs_received: int = 0
    msgs_written: int = 0
    batches_written: int = 0
    spooled_batches: int = 0
    db_errors: int = 0
    tcp_reconnects: int = 0
    last_flush_lag_ms: float | None = None


class LiveBeastWriter:
    """Reads Beast frames from TCP and writes micro-batches to PostgreSQL."""

    def __init__(self, cfg: LiveWriterConfig) -> None:
        self.cfg = cfg
        self.health = WriterHealth()
        self._stop = threading.Event()
        self._queue: queue.Queue[list[Observation]] = queue.Queue(maxsize=cfg.max_queue_batches)
        self._spool_seq = 0
        self._spool_lock = threading.Lock()
        self._conn: psycopg.Connection[tuple[object, ...]] | None = None
        self._ids: TargetIds | None = None
        self._ahead: datetime | None = None  # hour for which partitions were last made

    def stop(self) -> None:
        self._stop.set()

    def _spool_batch(self, batch: list[Observation]) -> None:
        if self.cfg.spool_dir is None or not batch:
            return
        self.cfg.spool_dir.mkdir(parents=True, exist_ok=True)
        with self._spool_lock:
            self._spool_seq += 1
            path = (
                self.cfg.spool_dir / f"spool-{int(time.time() * 1000)}-{self._spool_seq:06d}.jsonl"
            )
            data = encode_lines((o.to_json_dict() for o in batch), gz=False)
            path.write_bytes(data)
            self.health.spooled_batches += 1

    def _enqueue(self, batch: list[Observation]) -> None:
        if not batch:
            return
        try:
            self._queue.put_nowait(batch)
        except queue.Full:
            self._spool_batch(batch)

    def _ensure_db(self) -> tuple[psycopg.Connection[tuple[object, ...]], TargetIds]:
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(resolve_dsn(self.cfg.dsn))
            with self._conn.transaction():
                self._ids = ensure_target_ids(self._conn, self.cfg.target)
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

    def _close_db(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
            self._ids = None

    def _write_with_retry(self, batch: list[Observation]) -> bool:
        t0 = time.monotonic()
        try:
            self.health.msgs_written += self._load(batch)
            self.health.batches_written += 1
            self.health.last_flush_lag_ms = round((time.monotonic() - t0) * 1000.0, 2)
            return True
        except Exception:
            self.health.db_errors += 1
            self._close_db()
            self._spool_batch(batch)
            return False

    def _drain_spool(self) -> None:
        if self.cfg.spool_dir is None or not self.cfg.spool_dir.exists():
            return
        for path in sorted(self.cfg.spool_dir.glob("spool-*.jsonl")):
            if self._stop.is_set():
                return
            batch = list(read_observations(path))
            if not batch:
                path.unlink(missing_ok=True)
                continue
            try:
                self.health.msgs_written += self._load(batch)
                self.health.batches_written += 1
                path.unlink(missing_ok=True)
            except Exception:
                self.health.db_errors += 1
                self._close_db()
                return

    def _reader_loop(self) -> None:
        decoder = BeastDecoder(
            clock_hz=self.cfg.clock_hz, use_wall_clock=True, surface_ref=self.cfg.surface_ref
        )
        pending: list[Observation] = []
        last_flush = time.monotonic()
        backoff = self.cfg.reconnect_base_s

        while not self._stop.is_set():
            try:
                with socket.create_connection((self.cfg.host, self.cfg.port), timeout=1.0) as sock:
                    sock.settimeout(0.25)
                    backoff = self.cfg.reconnect_base_s
                    while not self._stop.is_set():
                        try:
                            chunk = sock.recv(65536)
                            if not chunk:
                                break
                            obs_list = decoder.feed(chunk)
                            if obs_list:
                                self.health.msgs_received += len(obs_list)
                                pending.extend(obs_list)
                        except TimeoutError:
                            pass
                        now = time.monotonic()
                        if pending and (
                            len(pending) >= self.cfg.batch_size
                            or now - last_flush >= self.cfg.flush_interval_s
                        ):
                            self._enqueue(pending)
                            pending = []
                            last_flush = now
            except OSError:
                if self._stop.is_set():
                    break
                self.health.tcp_reconnects += 1
                self._stop.wait(backoff)
                backoff = min(backoff * 2, self.cfg.reconnect_max_s)

        if pending:
            self._enqueue(pending)

    def _writer_loop(self) -> None:
        backoff = self.cfg.reconnect_base_s
        while not self._stop.is_set() or not self._queue.empty():
            self._drain_spool()
            try:
                batch = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            ok = self._write_with_retry(batch)
            if ok:
                backoff = self.cfg.reconnect_base_s
            else:
                self._stop.wait(backoff)
                backoff = min(backoff * 2, self.cfg.reconnect_max_s)
        self._drain_spool()
        self._close_db()

    def run(
        self,
        *,
        duration_s: float | None = None,
        on_status: Callable[[WriterHealth], None] | None = None,
        status_interval_s: float = 2.0,
    ) -> WriterHealth:
        """Run reader and writer threads until ``stop()`` or ``duration_s`` elapses."""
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
                if on_status is not None and time.monotonic() - last_status >= status_interval_s:
                    on_status(self.health)
                    last_status = time.monotonic()
                reader.join(timeout=0.2)
                writer.join(timeout=0.2)
        except KeyboardInterrupt:
            self.stop()
            reader.join(timeout=2.0)
            writer.join(timeout=2.0)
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
                "queue_depth": self._queue.qsize(),
            }
        )
