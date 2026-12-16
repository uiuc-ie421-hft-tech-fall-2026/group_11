"""Run readsb on the reference stream and say at which sample each message starts.

Sources:
    readsb (wiedehopf), https://github.com/wiedehopf/readsb at commit 5a43f40: demod_2400.c stamps
    a message 64 us after its start; sdr_ifile.c does not subtract the samples it carries over
    from the previous buffer (readsb.c, trailing_samples: 326 samples at 2.4 MS/s), so timestamps
    are 64 + 135.8 = 199.8 us late. We measured 199.78 to 199.93 us on synthetic IQ.
    net_io.c sends heartbeats to a new Beast client, which tells us it is connected.
"""

from __future__ import annotations

import contextlib
import queue
import shutil
import socket
import subprocess
import threading
import time
from dataclasses import dataclass

from adsb_trust.drift.config import DriftConfigError
from adsb_trust.drift.streams import RATE_HZ
from adsb_trust.iq.formats import DECODER_FORMATS, IqFormat
from adsb_trust.wire.beast import BeastReader

MLAT_HZ = 12e6


@dataclass(frozen=True)
class Heard:
    sample: float  # where the message starts in the reference stream
    payload: bytes


class DecoderError(RuntimeError):
    """The decoder did not start or stopped early."""


class Decoder:
    """Start it only once samples are flowing: readsb gives up after about 20 s without any."""

    def __init__(self, binary: str, fmt: IqFormat, delay_us: float) -> None:
        if shutil.which(binary) is None:
            raise DriftConfigError(f"{binary} not found; build it with scripts/build-decoders.sh")
        self.delay = delay_us * 1e-6 * RATE_HZ
        self._heard: queue.SimpleQueue[Heard] = queue.SimpleQueue()
        self.last_sample = 0.0
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        argv = [binary, "--device-type", "ifile", "--ifile", "-"]
        argv += ["--iformat", DECODER_FORMATS[fmt], "--quiet", "--net"]
        argv += ["--net-bind-address", "127.0.0.1", "--net-bo-port", str(port)]
        argv += ["--net-ro-interval", "0.05"]
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        try:
            self._sock = self._connect(port)
            first = self._sock.recv(1 << 16)
        except OSError as e:
            self.kill()
            raise DecoderError(f"{binary} did not open its Beast port") from e
        self._sock.settimeout(None)
        self._thread = threading.Thread(target=self._listen, args=(first,), daemon=True)
        self._thread.start()

    def _connect(self, port: int) -> socket.socket:
        for _ in range(200):
            if self.proc.poll() is not None:
                break
            with contextlib.suppress(ConnectionRefusedError):
                return socket.create_connection(("127.0.0.1", port), timeout=5)
            time.sleep(0.05)
        raise ConnectionRefusedError

    def _listen(self, data: bytes) -> None:
        reader = BeastReader()
        while data:
            for f in reader.feed(data):
                if f.type in (0x32, 0x33) and f.mlat:
                    at = f.mlat * RATE_HZ / MLAT_HZ - self.delay
                    self._heard.put(Heard(at, f.payload))
                    self.last_sample = at
            try:
                data = self._sock.recv(1 << 17)
            except OSError:
                return

    def feed(self, block: bytes) -> None:
        assert self.proc.stdin is not None
        try:
            self.proc.stdin.write(block)
            self.proc.stdin.flush()
        except BrokenPipeError as e:
            raise DecoderError("the decoder stopped early") from e

    def heard(self) -> list[Heard]:
        out = []
        with contextlib.suppress(queue.Empty):
            while True:
                out.append(self._heard.get_nowait())
        return out

    def finish(self) -> None:
        """End of samples: let the decoder work through what it still holds."""
        assert self.proc.stdin is not None
        with contextlib.suppress(BrokenPipeError):
            self.proc.stdin.close()
        self.proc.wait(30)
        self._thread.join(30)

    def kill(self) -> None:
        self.proc.kill()
        self.proc.wait()
        if self.proc.stdin is not None:
            with contextlib.suppress(BrokenPipeError):
                self.proc.stdin.close()
        if hasattr(self, "_sock"):
            self._sock.close()
