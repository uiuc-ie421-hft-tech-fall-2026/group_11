"""Aircraft that are completely stopped, and where they stand.

An aircraft counts as parked while its surface messages say speed zero (movement code 1) and its
reported positions stay together. A missing speed means "unknown", not "stopped". Only messages
received during that time are used, so an aircraft that later pushes back does no harm.

Sources:
    Surface movement field: J. Sun, "The 1090 Megahertz Riddle", 2nd ed., 2021, chapter on
    surface position, https://mode-s.org/decode/. Using fully stopped aircraft as reference
    points: Professor David Lariviere's suggestion, 2026-12-14. The thresholds are our own.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from adsb_trust.calib.geo import LocalFrame, Vec
from adsb_trust.calib.inputs import Capture
from adsb_trust.ingest.cpr_pairing import SurfaceCprPairer

MIN_POSITIONS = 5
MIN_SECONDS = 30.0
MAX_GAP_S = 120.0
MAX_SPREAD_M = 15.0


@dataclass(frozen=True)
class Parked:
    icao: str
    enu: Vec  # metres from the reference antenna
    start: float  # reference antenna's clock
    end: float
    positions: int


def _surface(payload: bytes) -> tuple[int, int, int, int] | None:
    """(movement, CPR format, CPR lat, CPR lon) of a DF17 surface position."""
    if payload[0] >> 3 != 17:
        return None
    me = int.from_bytes(payload[4:11], "big")
    if not 5 <= me >> 51 <= 8:
        return None
    return (me >> 44) & 0x7F, (me >> 34) & 1, (me >> 17) & 0x1FFFF, me & 0x1FFFF


def find_parked(
    capture: Capture, frame: LocalFrame, ref: tuple[float, float], ground_alt_m: float
) -> list[Parked]:
    """Parked aircraft heard by the reference antenna, one (the longest) stop per aircraft."""
    pairer = SurfaceCprPairer(ref)
    runs: dict[str, list[list[tuple[float, Vec | None]]]] = {}
    for t, payload, icao in zip(capture.t, capture.payloads, capture.icao, strict=True):
        if payload[0] >> 3 == 17 and 9 <= payload[4] >> 3 <= 22:  # airborne: ends any stop
            runs.setdefault(icao, []).append([])
            continue
        s = _surface(payload)
        if s is None:
            continue
        movement, fmt, lat, lon = s
        mine = runs.setdefault(icao, [[]])
        stopped = movement == 1
        pos = pairer.add(icao, float(t), fmt, lat, lon, 0.0 if stopped else None)
        if not stopped:
            mine.append([])
            continue
        if mine[-1] and t - mine[-1][-1][0] > MAX_GAP_S:
            mine.append([])
        mine[-1].append((float(t), None if pos is None else frame.enu(*pos, ground_alt_m)))
    out = []
    for icao in sorted(runs):
        best: Parked | None = None
        for run in runs[icao]:
            places = [p for _, p in run if p is not None]
            if len(places) < MIN_POSITIONS or run[-1][0] - run[0][0] < MIN_SECONDS:
                continue
            xyz = np.array(places)
            mid = np.median(xyz, axis=0)
            if np.linalg.norm(xyz - mid, axis=1).max() > MAX_SPREAD_M:
                continue
            if best is None or run[-1][0] - run[0][0] > best.end - best.start:
                best = Parked(icao, mid, run[0][0], run[-1][0], len(places))
        if best is not None:
            out.append(best)
    return out
