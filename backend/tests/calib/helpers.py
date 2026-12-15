"""Build captures from a list of (time, payload)."""

from adsb_trust.wire.beast import MLAT_MASK, BeastFrame, encode_frame


def beast(items: list[tuple[float, str]], offset: float = 0.0, ppm: float = 0.0) -> bytes:
    out = b""
    for t, hx in items:
        ticks = round((offset + t * (1 + ppm * 1e-6)) * 12e6) & MLAT_MASK
        payload = bytes.fromhex(hx)
        out += encode_frame(BeastFrame(0x33 if len(payload) == 14 else 0x32, ticks, 0, payload))
    return out
