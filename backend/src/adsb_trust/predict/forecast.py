"""One aircraft's predicted path from a moment, as the globe draws it (Phase 15, plan 04).

``intent`` is used because it scored best (docs/prediction.md). The typical error is the median
horizontal error of ``intent`` on the O'Hare recording at the scored horizons (run of 2026-12-18,
15 minutes, 203 aircraft); at other horizons the panel shows none.

Sources: our own scoring (docs/prediction.md, `adsbt predict eval --until 2026-12-18T01:25:20`).
"""

from __future__ import annotations

from typing import Any

from adsb_trust.predict.methods import Intent, Limits
from adsb_trust.predict.track import Segment

TYPICAL_ERROR_M = {10: 8.0, 30: 34.0, 60: 103.0, 120: 329.0}
MAX_TARGET_AGE_S = 10.0


def horizons(horizon_s: int, step_s: int) -> list[int]:
    """Every ``step_s`` up to ``horizon_s``, and the scored horizons within it."""
    out = set(range(step_s, horizon_s + 1, step_s)) | {h for h in TYPICAL_ERROR_M if h <= horizon_s}
    return sorted(out)


def forecast(seg: Segment, at: float, horizon_s: int = 120, step_s: int = 5) -> dict[str, Any]:
    """The prediction from ``at`` as JSON-ready data; unknown values left out. Without a recent
    position and velocity there are no points, and ``reason`` says why."""
    limits = Limits()
    hs = horizons(horizon_s, step_s)
    out: dict[str, Any] = {"icao": seg.icao, "t": at, "method": Intent.name}
    fix = seg.last_fix(at, limits.max_fix_age_s)
    if fix is None or seg.last_vel(at, limits.max_vel_age_s) is None:
        out["points"] = []
        out["reason"] = (
            f"no position in the last {limits.max_fix_age_s:g} s or no speed in the last "
            f"{limits.max_vel_age_s:g} s"
        )
        return out
    start: dict[str, Any] = {"t": fix.t, "lat": fix.lat, "lon": fix.lon}
    if fix.alt_ft is not None:
        start["alt_ft"] = fix.alt_ft
    if fix.ground is not None:
        start["ground"] = fix.ground
    out["from"] = start
    points = []
    for h, p in zip(hs, Intent(limits).predict(seg, [at], hs)[0], strict=True):
        assert p is not None  # same conditions as above
        point: dict[str, Any] = {
            "h": h,
            "t": at + h,
            "lat": round(p.lat, 6),
            "lon": round(p.lon, 6),
        }
        if p.alt_ft is not None:
            point["alt_ft"] = round(p.alt_ft)
        if h in TYPICAL_ERROR_M:
            point["typical_error_m"] = TYPICAL_ERROR_M[h]
        points.append(point)
    out["points"] = points
    target = seg.last_target(at, MAX_TARGET_AGE_S)
    autopilot = {}
    if target is not None and target.selected_ft is not None:
        autopilot["selected_alt_ft"] = target.selected_ft
    if target is not None and target.heading_deg is not None:
        autopilot["selected_heading_deg"] = round(target.heading_deg, 1)
    if autopilot:
        out["autopilot"] = autopilot
    return out
