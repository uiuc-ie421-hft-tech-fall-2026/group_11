"""Read calibration.toml and the Beast captures it names.

Sources: Beast framing in ``wire/beast.py``. DF11 parity carries the interrogator code in its
    low 7 bits: ICAO Annex 10 Vol. IV, 3.1.2.3.3 and 3.1.2.5.2.1; same rule in FlightAware
    dump1090-fa, mode_s.c, https://github.com/flightaware/dump1090.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from adsb_trust.calib.geo import Vec
from adsb_trust.iq.traffic import crc24
from adsb_trust.wire.beast import MLAT_MASK, BeastReader


class CalibError(ValueError):
    """The data cannot give an answer; the message says why."""


@dataclass(frozen=True)
class AntennaInput:
    name: str
    capture: Path
    alt_m: float | None = None  # height above the ellipsoid; the data cannot tell it
    alt_sigma_m: float = 10.0


@dataclass(frozen=True)
class CalibConfig:
    reference: AntennaInput
    lat: float
    lon: float
    alt_m: float
    others: tuple[AntennaInput, ...]
    ground_alt_m: float
    shared_clock: bool = False
    clock_hz: float = 12e6


def load_config(path: Path) -> CalibConfig:
    data = tomllib.loads(path.read_text("utf-8"))

    def antenna(d: dict[str, Any]) -> AntennaInput:
        alt = d.get("alt_m")
        return AntennaInput(
            str(d["name"]),
            path.parent / d["capture"],
            None if alt is None else float(alt),
            float(d.get("alt_sigma_m", 10.0)),
        )

    try:
        ref = data["reference"]
        cfg = CalibConfig(
            reference=antenna(ref),
            lat=float(ref["lat"]),
            lon=float(ref["lon"]),
            alt_m=float(ref["alt_m"]),
            others=tuple(antenna(a) for a in data["antenna"]),
            ground_alt_m=float(data["ground_alt_m"]),
            shared_clock=bool(data.get("shared_clock", False)),
            clock_hz=float(data.get("clock_hz", 12e6)),
        )
    except KeyError as e:
        raise CalibError(f"{path.name}: missing {e}") from e
    names = [cfg.reference.name, *(a.name for a in cfg.others)]
    if len(set(names)) != len(names):
        raise CalibError(f"{path.name}: antenna names must differ")
    return cfg


def address_of(payload: bytes) -> str | None:
    """Address of an aircraft's own DF17 or DF11 message, or None if damaged or another type.

    DF18 is left out: it can come from a ground station relaying for an aircraft elsewhere.
    """
    df = payload[0] >> 3
    if df not in (11, 17):
        return None
    syndrome = crc24(payload[:-3]) ^ int.from_bytes(payload[-3:], "big")
    if syndrome > (0x7F if df == 11 else 0):
        return None
    return payload[1:4].hex()


@dataclass(frozen=True)
class Capture:
    """Usable messages of one antenna. ``t`` is seconds of its own clock since its first frame."""

    t: Vec
    payloads: list[bytes]
    icao: list[str]


def read_capture(data: bytes, clock_hz: float = 12e6) -> Capture:
    known: dict[bytes, str | None] = {}
    ticks, payloads, icao = [], [], []
    last, wraps = None, 0
    for f in BeastReader().feed(data):
        if f.type not in (0x32, 0x33):
            continue
        if last is not None and f.mlat < last:
            if last - f.mlat > MLAT_MASK // 2:
                wraps += 1
            elif last - f.mlat > clock_hz:
                raise CalibError("receiver clock jumped backwards (restart?): split the capture")
        last = f.mlat
        if f.payload not in known:
            known[f.payload] = address_of(f.payload)
        addr = known[f.payload]
        if addr is not None:
            ticks.append(f.mlat + wraps * (MLAT_MASK + 1))
            payloads.append(f.payload)
            icao.append(addr)
    if not ticks:
        raise CalibError("no usable messages in the capture")
    first = ticks[0]
    return Capture(np.array([x - first for x in ticks]) / clock_hz, payloads, icao)
