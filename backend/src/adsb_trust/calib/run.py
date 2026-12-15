"""From capture files to antenna positions and a JSON report.

An antenna whose capture cannot be used is reported with the reason and left out of the joint
solution.

Sources: none needed (joins the modules of this package; see their docstrings).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from adsb_trust.calib.geo import LocalFrame
from adsb_trust.calib.inputs import CalibConfig, CalibError, Capture, read_capture
from adsb_trust.calib.match import match
from adsb_trust.calib.parked import Parked, find_parked
from adsb_trust.calib.solve import Differences, SolveOptions, check_enough, solve


def _differences(
    ref: Capture,
    other: Capture,
    parked: list[Parked],
    height: tuple[float, float] | None,
    shared_clock: bool,
) -> tuple[Differences, float]:
    """Time differences of parked aircraft's messages, and the clock rate difference."""
    m = match(ref, other)
    number = {p.icao: k for k, p in enumerate(parked)}
    who, t, lag = [], [], []
    for i, x in zip(m.index_a, m.lag, strict=True):
        k = number.get(ref.icao[i])
        if k is not None and parked[k].start <= ref.t[i] <= parked[k].end:
            who.append(k)
            t.append(ref.t[i])
            lag.append(x)
    rate = m.alignment.rate
    times, lags = np.array(t, dtype=float), np.array(lag, dtype=float)
    if shared_clock:  # no real rate difference: put back what the fitted line removed
        lags = lags + rate * times
    d = Differences(np.array(who, dtype=np.int64), times, lags, height)
    check_enough(d)
    return d, rate


def calibrate(
    cfg: CalibConfig, captures: dict[str, bytes], options: SolveOptions | None = None
) -> dict[str, Any]:
    """The report: one entry per antenna, with a position or the reason there is none."""
    opt = replace(options or SolveOptions(), shared_clock=cfg.shared_clock)
    frame = LocalFrame(cfg.lat, cfg.lon, cfg.alt_m)
    ref = read_capture(captures[cfg.reference.name], cfg.clock_hz)
    parked = find_parked(ref, frame, (cfg.lat, cfg.lon), cfg.ground_alt_m)
    antennas: list[dict[str, Any]] = []
    usable: list[tuple[dict[str, Any], Differences, float]] = []
    for a in cfg.others:
        entry: dict[str, Any] = {"name": a.name}
        antennas.append(entry)
        height = None if a.alt_m is None else (a.alt_m - cfg.alt_m, a.alt_sigma_m)
        try:
            other = read_capture(captures[a.name], cfg.clock_hz)
            d, rate = _differences(ref, other, parked, height, cfg.shared_clock)
            usable.append((entry, d, rate))
        except CalibError as e:
            entry.update(status="failed", reason=str(e))
    solutions = []
    if usable:
        places = np.array([p.enu for p in parked])
        solutions = solve(places, [d for _, d, _ in usable], opt, tick_s=1 / cfg.clock_hz)
    for (entry, d, rate), s in zip(usable, solutions, strict=True):
        lat, lon, alt = frame.geodetic(s.enu)
        notes = []
        if d.height is None:
            notes.append("no height given: error bars are approximate")
        if {"east", "north"} & set(s.weak):
            notes.append(f"horizontal error above {opt.max_sigma_m:g} m")
        if s.alternatives:
            notes.append("other positions fit as well")
        entry.update(
            status="weak" if notes else "ok",
            notes=notes,
            lat=round(lat, 7),
            lon=round(lon, 7),
            alt_m=round(alt, 2),
            enu_m=[round(float(v), 2) for v in s.enu],
            sigma_enu_m=[round(float(v), 2) for v in s.sigma],
            other_positions_enu_m=[[round(float(v), 1) for v in p] for p in s.alternatives],
            aircraft=s.aircraft,
            messages=s.messages,
            timing_sigma_ns=round(s.timing_sigma_s * 1e9, 1),
            clock_rate_ppm=round(rate * 1e6, 4),
        )
    return {
        "reference": {
            "name": cfg.reference.name,
            "lat": cfg.lat,
            "lon": cfg.lon,
            "alt_m": cfg.alt_m,
        },
        "parked": [
            {
                "icao": p.icao,
                "enu_m": [round(float(v), 1) for v in p.enu],
                "seconds": round(p.end - p.start, 1),
                "positions": p.positions,
            }
            for p in parked
        ],
        "antennas": antennas,
    }


def errors_against(report: dict[str, Any], truth: dict[str, Any]) -> dict[str, list[float]]:
    """Solved minus true ENU metres, for simulated data."""
    true = {a["name"]: a["enu_m"] for a in truth["antennas"]}
    return {
        a["name"]: [round(x - y, 2) for x, y in zip(a["enu_m"], true[a["name"]], strict=True)]
        for a in report["antennas"]
        if a["status"] != "failed"
    }
