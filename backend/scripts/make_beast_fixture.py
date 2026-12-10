"""Build fixtures/captures/sample.beast deterministically.

The frames are textbook examples from the pyModeS documentation, not real traffic.
The file deliberately contains every Beast parsing trap: an MLAT counter and a signal
byte equal to 0x1A (escaped), a heartbeat, a receiver status frame, a frame with a broken
CRC, and garbage bytes before the first frame.
Run from backend/: uv run python scripts/make_beast_fixture.py
"""

from __future__ import annotations

from pathlib import Path

from adsb_trust.wire.beast import BeastFrame, encode_frame

HZ = 12_000_000
BASE = 0x1A_0000_0000  # starts with a 0x1A byte, so the counter itself needs escaping

EVEN = "8d40621d58c382d690c8ac2863a7"
ODD = "8d40621d58c386435cc412692ad6"
VELOCITY = "8d485020994409940838175b284f"
IDENT = "8d4840d6202cc371c32ce0576098"
AIRSPEED = "8da05f219b06b6af189400cbc33f"
BAD_CRC = "8d40621d58c382d690c8ac2863a8"  # last bit flipped


def long_frame(t: float, hexmsg: str, signal: int) -> bytes:
    return encode_frame(BeastFrame(0x33, BASE + int(t * HZ), signal, bytes.fromhex(hexmsg)))


def build() -> bytes:
    out = bytearray(b"\x00\x42\x1a\x99\x07")  # junk before the first frame (resync test)
    out += long_frame(0.0, IDENT, 0x80)
    out += long_frame(0.5, EVEN, 0x1A)  # signal byte equals the escape byte
    out += long_frame(1.0, ODD, 0x7F)  # pairs with EVEN -> 52.2658, 3.9389
    out += encode_frame(BeastFrame(0x31, 0, 0, b"\x00\x00"))  # heartbeat
    out += long_frame(1.5, VELOCITY, 0x60)
    out += encode_frame(BeastFrame(0x34, BASE + int(1.6 * HZ), 0, bytes(14)))  # status frame
    out += long_frame(2.0, AIRSPEED, 0x40)
    out += long_frame(2.5, BAD_CRC, 0x50)
    # a counter value whose low bytes are 0x1A as well
    ticks = ((BASE + int(2.8 * HZ)) & ~0xFFFF) | 0x1A1A
    out += encode_frame(BeastFrame(0x33, ticks, 0x90, bytes.fromhex(EVEN)))
    for i in range(1, 29):
        out += long_frame(3.0 + i, EVEN if i % 2 else ODD, 0x80 + i)
    return bytes(out)


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[2] / "fixtures" / "captures" / "sample.beast"
    path.write_bytes(build())
    print(f"wrote {path} ({path.stat().st_size} bytes)")
