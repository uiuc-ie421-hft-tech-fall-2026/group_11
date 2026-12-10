"""Mode-S Beast binary framing (dump1090 port 30005), reader and writer.

Frame: 0x1A, type byte, 6-byte MLAT counter, 1 signal byte, payload. Any literal 0x1A
after the type byte is sent twice. Types: '1' Mode A/C (2-byte payload), '2' Mode S short
(7), '3' Mode S long (14), '4' receiver status (14). dump1090's idle heartbeat is a
type '1' frame whose body is all zeros.

Sources:
    FlightAware dump1090-fa, net_io.c (Beast writer/reader, escaping, heartbeat),
    https://github.com/flightaware/dump1090 (checked 2026-12-10).
    Jetvision, "Mode-S Beast: Data Output Formats",
    https://wiki.jetvision.de/wiki/Mode-S_Beast:Data_Output_Formats
"""

from __future__ import annotations

from dataclasses import dataclass, field

ESC = 0x1A
PAYLOAD_LEN = {0x31: 2, 0x32: 7, 0x33: 14, 0x34: 14}
MLAT_MASK = (1 << 48) - 1


@dataclass(frozen=True, slots=True)
class BeastFrame:
    type: int  # 0x31..0x34
    mlat: int  # 48-bit counter
    signal: int  # 0..255; 0 means "no level"
    payload: bytes

    @property
    def is_heartbeat(self) -> bool:
        return self.type == 0x31 and self.mlat == 0 and self.signal == 0 and not any(self.payload)


def encode_frame(frame: BeastFrame) -> bytes:
    """Bytes for one frame, with every 0x1A after the type byte doubled."""
    if frame.type not in PAYLOAD_LEN:
        raise ValueError(f"unknown Beast frame type {frame.type:#x}")
    if len(frame.payload) != PAYLOAD_LEN[frame.type]:
        raise ValueError("payload length does not match frame type")
    body = (frame.mlat & MLAT_MASK).to_bytes(6, "big") + bytes([frame.signal]) + frame.payload
    escaped = body.replace(bytes([ESC]), bytes([ESC, ESC]))
    return bytes([ESC, frame.type]) + escaped


@dataclass
class BeastReader:
    """Streaming parser. Feed it arbitrary chunks; it returns complete frames.

    Bytes that cannot belong to a frame are skipped and counted in ``dropped_bytes``; the
    reader resynchronises on the next unescaped 0x1A followed by a valid type byte.
    """

    dropped_bytes: int = 0
    _buf: bytearray = field(default_factory=bytearray)

    def feed(self, chunk: bytes) -> list[BeastFrame]:
        self._buf.extend(chunk)
        frames: list[BeastFrame] = []
        while True:
            result = self._try_one()
            if result is None:
                break
            if result is not _SKIPPED:
                frames.append(result)  # type: ignore[arg-type]
        return frames

    def _try_one(self) -> BeastFrame | object | None:
        buf = self._buf
        # find a start: 0x1A followed by a known type byte
        start = 0
        while start < len(buf):
            if buf[start] == ESC:
                if start + 1 >= len(buf):
                    break
                if buf[start + 1] in PAYLOAD_LEN:
                    break
                # 0x1A followed by junk (or a doubled 0x1A out of sync): skip one byte
            start += 1
        if start:
            self.dropped_bytes += start
            del buf[:start]
        if len(buf) < 2:
            return None
        ftype = buf[1]
        need = 7 + PAYLOAD_LEN[ftype]
        body = bytearray()
        i = 2
        while len(body) < need:
            if i >= len(buf):
                return None  # wait for more bytes
            b = buf[i]
            if b == ESC:
                if i + 1 >= len(buf):
                    return None
                if buf[i + 1] == ESC:
                    body.append(ESC)
                    i += 2
                    continue
                # unescaped 0x1A inside a frame: this frame is broken, resync here
                self.dropped_bytes += i
                del buf[:i]
                return _SKIPPED
            body.append(b)
            i += 1
        del buf[:i]
        return BeastFrame(
            type=ftype,
            mlat=int.from_bytes(body[0:6], "big"),
            signal=body[6],
            payload=bytes(body[7:]),
        )


_SKIPPED = object()
