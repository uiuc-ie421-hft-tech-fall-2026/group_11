"""IQ over TCP: a server that streams a replayed file like a networked SDR, and a client.

The server (``adsbt iq serve``) is the "mock socket stream": it plays an IQ file at its real
rate and sends the same bytes to every connected client from the moment that client connects,
the way a networked radio does (no history for late joiners). A client that cannot keep up is
disconnected rather than allowed to slow the others or the clock, and the drop is counted.

The client (``adsbt iq read``) connects to such a stream (our server now, a real radio's
stream later), writes whole samples to stdout or a FIFO for the decoder, and reconnects with
capped exponential backoff if the connection drops. It never writes a partial sample, so the
decoder's I/Q alignment survives a reconnect.

Sources:
    Python asyncio streams, https://docs.python.org/3/library/asyncio-stream.html ;
    dump1090-fa net_io.c (clients receive data from when they connect; slow clients are
    dropped), see CREDITS.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import BinaryIO

from adsb_trust.iq.files import IqInput
from adsb_trust.iq.formats import IqFormat, bytes_per_sample
from adsb_trust.iq.replay import ReplayStats, timed_chunks


@dataclass
class ServerStats:
    replay: ReplayStats = field(default_factory=ReplayStats)
    clients_served: int = 0
    clients_dropped_slow: int = 0


class IqServer:
    """Stream ``src`` at its sample rate to every TCP client."""

    def __init__(
        self,
        src: IqInput,
        *,
        speed: float = 1.0,
        chunk_ms: float = 10.0,
        loop: bool = False,
        wait_for_client: bool = False,
        client_queue_chunks: int = 200,
    ) -> None:
        self.src = src
        self.speed = speed
        self.chunk_ms = chunk_ms
        self.loop = loop
        self.wait_for_client = wait_for_client
        self.client_queue_chunks = client_queue_chunks
        self.stats = ServerStats()
        self._clients: dict[asyncio.Queue[bytes | None], asyncio.StreamWriter] = {}
        self._first_client = asyncio.Event()
        self._server: asyncio.Server | None = None

    @property
    def port(self) -> int:
        assert self._server is not None
        sock: socket.socket = self._server.sockets[0]
        return int(sock.getsockname()[1])

    async def start(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self._server = await asyncio.start_server(self._handle, host, port)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        q: asyncio.Queue[bytes | None] = asyncio.Queue(self.client_queue_chunks)
        self._clients[q] = writer
        self.stats.clients_served += 1
        self._first_client.set()
        try:
            while (chunk := await q.get()) is not None:
                writer.write(chunk)
                await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            self._clients.pop(q, None)
            writer.close()
            with contextlib.suppress(ConnectionError, OSError):
                await writer.wait_closed()

    def _broadcast(self, chunk: bytes | None) -> None:
        for q in list(self._clients):
            try:
                q.put_nowait(chunk)
            except asyncio.QueueFull:
                self.stats.clients_dropped_slow += 1
                # close() would wait for a client that may never read again
                self._clients.pop(q).transport.abort()
                with contextlib.suppress(asyncio.QueueEmpty):
                    while True:
                        q.get_nowait()
                q.put_nowait(None)

    async def run(self) -> ServerStats:
        """Replay once (or forever with loop), then close every client and stop."""
        assert self._server is not None, "call start() first"
        if self.wait_for_client:
            await self._first_client.wait()
        loop = asyncio.get_running_loop()
        start = loop.time()
        for due, chunk in timed_chunks(
            self.src,
            speed=self.speed,
            chunk_ms=self.chunk_ms,
            loop=self.loop,
            stats=self.stats.replay,
        ):
            if due is not None:
                wait = start + due - loop.time()
                if wait > 0:
                    await asyncio.sleep(wait)
                else:
                    self.stats.replay.max_lag_s = max(self.stats.replay.max_lag_s, -wait)
            else:
                await asyncio.sleep(0)
            self._broadcast(chunk)
        self._broadcast(None)
        while self._clients:
            await asyncio.sleep(0.01)
        self._server.close()
        await self._server.wait_closed()
        return self.stats


@dataclass
class ClientStats:
    bytes: int = 0
    attempts: int = 0
    connections: int = 0
    dropped_partial_bytes: int = 0


def read_stream(
    host: str,
    port: int,
    sink: BinaryIO,
    fmt: IqFormat,
    *,
    reconnect: bool = True,
    max_attempts: int | None = None,
    backoff: tuple[float, float] = (0.5, 8.0),
    connect_timeout: float = 5.0,
    sleep: Callable[[float], None] = time.sleep,
) -> ClientStats:
    """Copy an IQ stream from ``host:port`` to ``sink`` in whole samples.

    Returns when the stream ends and ``reconnect`` is off, after ``max_attempts`` connection
    attempts, or when the sink's reader goes away.
    """
    bps = bytes_per_sample(fmt)
    stats = ClientStats()
    delay = backoff[0]
    while max_attempts is None or stats.attempts < max_attempts:
        stats.attempts += 1
        carry = b""
        try:
            with socket.create_connection((host, port), timeout=connect_timeout) as s:
                s.settimeout(None)
                stats.connections += 1
                delay = backoff[0]
                while data := s.recv(1 << 16):
                    data = carry + data
                    whole = len(data) - len(data) % bps
                    carry = data[whole:]
                    if whole:
                        sink.write(data[:whole])
                        sink.flush()
                        stats.bytes += whole
        except BrokenPipeError:
            return stats
        except OSError:
            if not reconnect:
                raise
            sleep(delay)
            delay = min(delay * 2, backoff[1])
            continue
        stats.dropped_partial_bytes += len(carry)
        if not reconnect:
            return stats
        sleep(delay)
    return stats
