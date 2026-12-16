import shutil

import pytest

from adsb_trust.drift.measure import Difference, Message
from adsb_trust.iq.traffic import surface_position_stopped


def need_readsb() -> None:
    if shutil.which("readsb") is None:
        pytest.skip("readsb not on PATH (scripts/build-decoders.sh)")


def surface(
    t: float,
    icao: int = 0xDE0001,
    *,
    lat: float = 41.98,
    odd: bool = False,
    moving: bool = False,
    differences: dict[str, Difference] | None = None,
) -> Message:
    frame = bytearray.fromhex(surface_position_stopped(icao, lat, -87.9, odd=odd))
    if moving:
        frame[4] = (frame[4] & 0xF8) | 2  # movement code 1 -> 33 (parity is not checked here)
    return Message(t, f"{icao:06x}", bytes(frame), differences or {})
