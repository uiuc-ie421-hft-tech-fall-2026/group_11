import asyncio
import io
import socket
import threading
from pathlib import Path

import pytest

from adsb_trust.iq.files import IqInput
from adsb_trust.iq.net import IqServer, read_stream


def _src(tmp_path: Path, samples: int = 4000) -> IqInput:
    p = tmp_path / "x.sc16q11"
    p.write_bytes(bytes(i % 251 for i in range(samples * 4)))
    return IqInput(p, "sc16q11", 100_000.0)


async def _read_all(port: int) -> bytes:
    r, w = await asyncio.open_connection("127.0.0.1", port)
    data = await r.read()
    w.close()
    return data


def test_client_gets_the_whole_file(tmp_path: Path) -> None:
    asyncio.run(_test_client_gets_the_whole_file(tmp_path))


async def _test_client_gets_the_whole_file(tmp_path: Path) -> None:
    src = _src(tmp_path)
    server = IqServer(src, speed=0, wait_for_client=True)
    await server.start()
    data, stats = await asyncio.gather(_read_all(server.port), server.run())
    assert data == src.path.read_bytes()
    assert stats.clients_served == 1 and stats.clients_dropped_slow == 0


def test_late_joiner_gets_only_new_samples(tmp_path: Path) -> None:
    asyncio.run(_test_late_joiner_gets_only_new_samples(tmp_path))


async def _test_late_joiner_gets_only_new_samples(tmp_path: Path) -> None:
    src = _src(tmp_path, 40_000)  # 0.4 s at 100 kS/s
    server = IqServer(src, speed=1, chunk_ms=10)
    await server.start()
    run = asyncio.create_task(server.run())
    await asyncio.sleep(0.2)
    data = await _read_all(server.port)
    await run
    whole = src.path.read_bytes()
    assert 0 < len(data) < len(whole) and len(data) % 4 == 0
    assert whole.endswith(data)


def test_slow_client_is_dropped(tmp_path: Path) -> None:
    asyncio.run(_test_slow_client_is_dropped(tmp_path))


async def _test_slow_client_is_dropped(tmp_path: Path) -> None:
    src = _src(tmp_path, 400_000)
    server = IqServer(src, speed=0, client_queue_chunks=1, wait_for_client=True)
    await server.start()
    r, w = await asyncio.open_connection("127.0.0.1", server.port)  # never reads
    stats = await asyncio.wait_for(server.run(), 20)
    assert stats.clients_dropped_slow == 1
    w.close()


def _one_shot_server(payloads: list[bytes]) -> int:
    """A plain TCP server that sends each payload on one connection, then closes."""
    srv = socket.create_server(("127.0.0.1", 0))
    port = srv.getsockname()[1]

    def run() -> None:
        for p in payloads:
            conn, _ = srv.accept()
            conn.sendall(p)
            conn.close()
        srv.close()

    threading.Thread(target=run, daemon=True).start()
    return port


def test_read_stream_drops_partial_samples_across_reconnects() -> None:
    port = _one_shot_server([b"A" * 10, b"B" * 8])  # 10 bytes = 2.5 sc16q11 samples
    sink = io.BytesIO()
    st = read_stream("127.0.0.1", port, sink, "sc16q11", max_attempts=2, sleep=lambda s: None)
    assert sink.getvalue() == b"A" * 8 + b"B" * 8
    assert st.connections == 2 and st.dropped_partial_bytes == 2 and st.bytes == 16


def test_read_stream_no_reconnect_and_refused() -> None:
    port = _one_shot_server([b"C" * 4])
    sink = io.BytesIO()
    st = read_stream("127.0.0.1", port, sink, "uc8", reconnect=False)
    assert sink.getvalue() == b"C" * 4 and st.connections == 1
    free = socket.create_server(("127.0.0.1", 0))
    dead = free.getsockname()[1]
    free.close()
    with pytest.raises(OSError):
        read_stream("127.0.0.1", dead, sink, "uc8", reconnect=False)
    waits: list[float] = []
    st = read_stream("127.0.0.1", dead, sink, "uc8", max_attempts=4, sleep=waits.append,
                     backoff=(0.5, 1.0))  # fmt: skip
    assert st.attempts == 4 and st.connections == 0 and waits == [0.5, 1.0, 1.0, 1.0]


class Hangup(io.BytesIO):
    def write(self, b) -> int:  # type: ignore[no-untyped-def, override]
        raise BrokenPipeError


def test_read_stream_stops_when_sink_goes_away() -> None:
    port = _one_shot_server([b"D" * 8])
    st = read_stream("127.0.0.1", port, Hangup(), "uc8")
    assert st.connections == 1
