"""Synthetic moving aircraft for test IQ: DF17 messages built from a simple flight plan.

``adsbt iq synth`` alone repeats four textbook frames, which is enough to test the signal
path but puts nothing on a map. This module makes a small made-up fleet fly straight lines
and encodes what each aircraft would broadcast: airborne position (even and odd CPR, twice a
second), airborne velocity (twice a second) and identification (every 5 s). The globe then
has moving aircraft with known true positions, and a test can check that what comes out of
the decoder matches. This is message *encoding* for test data, not decoding (decoding is done
by readsb, an off-the-shelf decoder).

All aircraft are made up and flagged: callsigns start with ``SYN`` and the files are marked
synthetic in their manifest.

Sources:
    J. Sun, The 1090 Megahertz Riddle, 2nd ed., TU Delft OPEN Publishing, 2021,
    https://mode-s.org/decode/ : DF17 layout and CRC (chapter "ADS-B basics", generator
    0x1FFF409), identification (TC 1-4, 6-bit character set), airborne position (TC 9-18,
    12-bit altitude with the Q bit, CPR with NZ = 15 and 17 bits), airborne velocity
    (TC 19 subtype 1), surface position (TC 5-8, movement and track fields, CPR over 90
    degrees instead of 360).
    pyModeS 3.7.0 ``position.cprNL`` (number of longitude zones), the same library that
    checks the frames (CREDITS.md).
    E. Williams, "Aviation Formulary V1.47", https://edwilliams.org/avform147.htm
    (point at a given distance and course on a sphere).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from pyModeS.position import cprNL

EARTH_RADIUS_M = 6_371_008.8
KT_MS = 1852.0 / 3600.0
CHARSET = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"
GENERATOR = 0x1FFF409
NZ = 15
CPR_BITS = 1 << 17

POSITION_PERIOD_S = 0.5
VELOCITY_PERIOD_S = 0.5
IDENT_PERIOD_S = 5.0


def crc24(data: bytes) -> int:
    """Mode S parity of ``data`` (the first 88 bits of an extended squitter)."""
    reg = int.from_bytes(data, "big") << 24
    nbits = len(data) * 8 + 24
    for i in range(nbits - 1, 23, -1):
        if reg & (1 << i):
            reg ^= GENERATOR << (i - 24)
    return reg & 0xFFFFFF


def _df17(icao: int, me: int) -> str:
    head = bytes([0x8D]) + icao.to_bytes(3, "big") + me.to_bytes(7, "big")
    return (head + crc24(head).to_bytes(3, "big")).hex().upper()


def identification(icao: int, callsign: str, category: int = 0) -> str:
    """TC 4 identification (category set A, ``category`` 0-7)."""
    cs = callsign.upper().ljust(8)[:8]
    me = (4 << 51) | (category << 48)
    for i, ch in enumerate(cs):
        code = CHARSET.find(ch)
        if ch == "#" or code < 0:
            raise ValueError(f"{callsign!r}: only A-Z, 0-9 and space can be sent")
        me |= code << (42 - 6 * i)
    return _df17(icao, me)


def altitude_code(alt_ft: float) -> int:
    """12-bit barometric altitude with Q = 1 (25 ft steps, -1000 to 50175 ft)."""
    n = int(round((alt_ft + 1000) / 25))
    if not 0 <= n < 1 << 11:
        raise ValueError(f"altitude {alt_ft} ft is out of the 25 ft encoding range")
    return ((n >> 4) << 5) | (1 << 4) | (n & 0xF)


def cpr_encode(lat: float, lon: float, odd: bool, surface: bool = False) -> tuple[int, int]:
    i = int(odd)
    span = 90.0 if surface else 360.0
    dlat = span / (4 * NZ - i)
    yz = math.floor(CPR_BITS * (lat % dlat) / dlat + 0.5)
    rlat = dlat * (yz / CPR_BITS + math.floor(lat / dlat))
    dlon = span / max(cprNL(rlat) - i, 1)
    xz = math.floor(CPR_BITS * (lon % dlon) / dlon + 0.5)
    return yz % CPR_BITS, xz % CPR_BITS


def airborne_position(icao: int, lat: float, lon: float, alt_ft: float, odd: bool) -> str:
    """TC 11 airborne position with barometric altitude."""
    yz, xz = cpr_encode(lat, lon, odd)
    me = (11 << 51) | (altitude_code(alt_ft) << 36) | (int(odd) << 34) | (yz << 17) | xz
    return _df17(icao, me)


def surface_position_stopped(icao: int, lat: float, lon: float, odd: bool) -> str:
    """TC 7 surface position of an aircraft standing still (movement 1), track not valid."""
    yz, xz = cpr_encode(lat, lon, odd, surface=True)
    me = (7 << 51) | (1 << 44) | (int(odd) << 34) | (yz << 17) | xz
    return _df17(icao, me)


def acquisition_squitter(icao: int) -> str:
    """DF11 acquisition squitter (56 bits): the address and parity only, about once a second."""
    head = bytes([0x5D]) + icao.to_bytes(3, "big")
    return (head + crc24(head).to_bytes(3, "big")).hex().upper()


def airborne_velocity(icao: int, gs_kt: float, track_deg: float, vrate_fpm: float) -> str:
    """TC 19 subtype 1 (ground speed), barometric vertical rate."""
    v_ew = gs_kt * math.sin(math.radians(track_deg))
    v_ns = gs_kt * math.cos(math.radians(track_deg))
    ew, ns = round(abs(v_ew)) + 1, round(abs(v_ns)) + 1
    vr = round(abs(vrate_fpm) / 64) + 1
    if max(ew, ns) > 1023 or vr > 511:
        raise ValueError("speed or vertical rate too large for subtype 1")
    me = (19 << 51) | (1 << 48)
    me |= (int(v_ew < 0) << 42) | (ew << 32) | (int(v_ns < 0) << 31) | (ns << 21)
    me |= (1 << 20) | (int(vrate_fpm < 0) << 19) | (vr << 10)
    return _df17(icao, me)


@dataclass(frozen=True)
class Flight:
    """A made-up aircraft flying a straight line at constant speed and climb rate."""

    icao: int
    callsign: str
    lat: float
    lon: float
    alt_ft: float
    gs_kt: float
    track_deg: float
    vrate_fpm: float = 0.0

    def at(self, t: float) -> tuple[float, float, float]:
        """(lat, lon, alt_ft) after ``t`` seconds (great circle on a sphere)."""
        d = self.gs_kt * KT_MS * t / EARTH_RADIUS_M
        p1, l1, tc = math.radians(self.lat), math.radians(self.lon), math.radians(self.track_deg)
        p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(tc))
        l2 = l1 + math.atan2(
            math.sin(tc) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2)
        )
        lon = (math.degrees(l2) + 540.0) % 360.0 - 180.0
        return math.degrees(p2), lon, self.alt_ft + self.vrate_fpm * t / 60.0


#: Demo fleet around the professor's receiver site (near Willis Tower, Chicago). Positions
#: and callsigns are invented; tracks cross the area so the globe shows motion. The addresses
#: (DE0001-DE0006) were chosen because no aircraft in the tar1090-db / Mictronics database
#: (2026-12-07) has an address starting DE, so they cannot be mistaken for a registered
#: aircraft or pick up a real owner's details from readsb's --db-file. (Our first choice,
#: A0A001-A0A006, turned out to be registered US aircraft.)
CHICAGO = (41.8789, -87.6359)
DEMO_FLEET: tuple[Flight, ...] = (
    Flight(0xDE0001, "SYN001", 41.95, -87.90, 6000, 220, 95, 1200),
    Flight(0xDE0002, "SYN002", 41.70, -87.40, 11000, 280, 300, -800),
    Flight(0xDE0003, "SYN003", 42.05, -87.60, 24000, 420, 185, 0),
    Flight(0xDE0004, "SYN004", 41.80, -88.05, 35000, 460, 70, 0),
    Flight(0xDE0005, "SYN005", 41.65, -87.75, 3500, 160, 20, -600),
    Flight(0xDE0006, "SYN006", 41.98, -87.30, 18000, 360, 240, 500),
)


@dataclass(frozen=True)
class Message:
    t: float
    hex: str
    icao: str
    kind: str  # "position", "velocity" or "ident"
    lat: float | None = None
    lon: float | None = None
    alt_ft: float | None = None


def messages(
    fleet: Sequence[Flight], seconds: float, start_s: float, rng: np.random.Generator
) -> list[Message]:
    """Every message the fleet sends, sorted by time. Each aircraft gets a random phase."""
    out: list[Message] = []
    for f in fleet:
        hexid = f"{f.icao:06x}"
        phase = rng.uniform(0, POSITION_PERIOD_S)
        k = 0
        t = start_s + phase
        while t < seconds:
            lat, lon, alt = f.at(t - start_s)
            hx = airborne_position(f.icao, lat, lon, alt, odd=bool(k % 2))
            out.append(Message(round(t, 9), hx, hexid, "position", lat, lon, alt))
            k += 1
            t += POSITION_PERIOD_S
        t = start_s + rng.uniform(0, VELOCITY_PERIOD_S)
        while t < seconds:
            hx = airborne_velocity(f.icao, f.gs_kt, f.track_deg, f.vrate_fpm)
            out.append(Message(round(t, 9), hx, hexid, "velocity"))
            t += VELOCITY_PERIOD_S
        t = start_s + rng.uniform(0, 1.0)
        while t < seconds:
            out.append(Message(round(t, 9), identification(f.icao, f.callsign), hexid, "ident"))
            t += IDENT_PERIOD_S
    out.sort(key=lambda m: m.t)
    return out
