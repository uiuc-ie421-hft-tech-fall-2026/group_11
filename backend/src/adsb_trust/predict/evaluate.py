"""Score predictors against what the aircraft actually did.

For every track segment, anchors fall every ``every_s`` seconds (multiples of it since 1970, so
they do not depend on where a segment starts). At each anchor every method predicts each horizon;
the truth is the stored position at anchor + horizon, interpolated between the two around it if
they are at most ``max_truth_gap_s`` apart. Methods are compared on the same cases: those where
the truth is known and every method answered.

Errors are in metres in a flat frame at the true position: horizontal, along the aircraft's track
at the anchor (positive: predicted too far ahead) and across it (positive: to the right), and
vertical in feet (positive: predicted too high). The flight phase is decided from the past only:
ground, turning (more than ``turn_deg_s``), climb or descent (more than ``climb_fpm``), level.

Only data times are used, never the clock, so the same data always gives the same report.

Sources:
    Splitting the error along and across the track: the usual decomposition for trajectory
    prediction, e.g. R. A. Paielli and H. Erzberger, "Conflict Probability Estimation for Free
    Flight", Journal of Guidance, Control, and Dynamics 20(3), 1997. The 95 % ellipse of two
    independent axes: the chi-square distribution with 2 degrees of freedom, 95 % point 5.991
    (Bar-Shalom, Li and Kirubarajan 2001, see ``methods``). Percentiles: numpy's default linear
    interpolation.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field

import numpy as np

from adsb_trust.predict.geo import to_local
from adsb_trust.predict.methods import Limits, Method
from adsb_trust.predict.track import Segment, turn_rate

PHASES = ("ground", "turning", "climb", "descent", "level")
CHI2_2DOF_95 = 5.991


@dataclass(frozen=True)
class EvalConfig:
    horizons: tuple[float, ...] = (10.0, 30.0, 60.0, 120.0)
    every_s: float = 10.0
    max_truth_gap_s: float = 10.0
    turn_deg_s: float = 1.0
    climb_fpm: float = 500.0
    limits: Limits = field(default_factory=Limits)


@dataclass(frozen=True, slots=True)
class Sample:
    """One method's error at one anchor and horizon."""

    method: str
    horizon: float
    phase: str | None
    icao: str
    anchor: float
    err_m: float
    along_m: float | None
    cross_m: float | None
    err_ft: float | None
    inside95: bool | None


@dataclass(frozen=True)
class Row:
    """Error statistics of one method, horizon and phase ("all" for every phase)."""

    method: str
    horizon: float
    phase: str
    n: int
    p50_m: float
    p95_m: float
    along_p50_m: float | None
    cross_p50_m: float | None
    n_alt: int
    alt_p50_ft: float | None
    inside95: float | None


def anchors(seg: Segment, every_s: float) -> list[float]:
    """Multiples of ``every_s`` within the segment."""
    first = math.ceil(seg.start / every_s)
    last = math.floor(seg.end / every_s)
    return [k * every_s for k in range(first, last + 1)]


def phase(seg: Segment, t: float, cfg: EvalConfig) -> str | None:
    """The flight phase at ``t`` from messages up to ``t``; None when it cannot be told."""
    lim = cfg.limits
    fix = seg.last_fix(t, lim.max_fix_age_s)
    if fix is not None and fix.ground:
        return "ground"
    vel = seg.last_vel(t, lim.max_vel_age_s)
    if vel is None:
        return None
    rate = turn_rate(seg.recent_vels(t, lim.turn_window_s))
    if rate is not None and abs(rate) >= cfg.turn_deg_s:
        return "turning"
    if vel.vrate_fpm is None:
        return None
    if vel.vrate_fpm >= cfg.climb_fpm:
        return "climb"
    if vel.vrate_fpm <= -cfg.climb_fpm:
        return "descent"
    return "level"


@dataclass
class Scored:
    samples: list[Sample]
    answered: dict[str, int]  # cases with a known truth where the method answered
    possible: int  # cases with a known truth
    segments: int
    aircraft: int


def score(segments: Iterable[Segment], methods: Sequence[Method], cfg: EvalConfig) -> Scored:
    """Every method's errors on every case where all of them answered."""
    samples: list[Sample] = []
    answered = dict.fromkeys((m.name for m in methods), 0)
    possible = 0
    segs = sorted(segments, key=lambda s: (s.icao, s.start))
    for seg in segs:
        times = anchors(seg, cfg.every_s)
        if not times:
            continue
        grids = [m.predict(seg, times, cfg.horizons) for m in methods]
        for ai, a in enumerate(times):
            vel = seg.last_vel(a, cfg.limits.max_vel_age_s)
            ph = phase(seg, a, cfg)
            theta = None if vel is None else math.radians(float(vel.track_deg or 0.0))
            for hi, h in enumerate(cfg.horizons):
                truth = seg.truth(a + h, cfg.max_truth_gap_s)
                if truth is None:
                    continue
                possible += 1
                preds = [g[ai][hi] for g in grids]
                for m, p in zip(methods, preds, strict=True):
                    answered[m.name] += p is not None
                if any(p is None for p in preds):
                    continue
                for m, p in zip(methods, preds, strict=True):
                    assert p is not None
                    east, north = to_local(truth.lat, truth.lon, p.lat, p.lon)
                    along = cross = None
                    if theta is not None:
                        along = east * math.sin(theta) + north * math.cos(theta)
                        cross = east * math.cos(theta) - north * math.sin(theta)
                    err_ft = None
                    if p.alt_ft is not None and truth.alt_ft is not None:
                        err_ft = p.alt_ft - truth.alt_ft
                    inside = None
                    if p.sigma_m is not None:
                        se, sn = p.sigma_m
                        inside = (east / se) ** 2 + (north / sn) ** 2 <= CHI2_2DOF_95
                    samples.append(
                        Sample(
                            m.name, h, ph, seg.icao, a, math.hypot(east, north),
                            along, cross, err_ft, inside,
                        )
                    )  # fmt: skip
    return Scored(samples, answered, possible, len(segs), len({s.icao for s in segs}))


def _median_abs(values: list[float]) -> float | None:
    return float(np.median(np.abs(values))) if values else None


def summarise(scored: Scored, method_names: Sequence[str], cfg: EvalConfig) -> list[Row]:
    """Rows per horizon, phase ("all" first, then ``PHASES``) and method, leaving out empty ones."""
    groups: dict[tuple[str, float, str], list[Sample]] = defaultdict(list)
    for s in scored.samples:
        groups[(s.method, s.horizon, "all")].append(s)
        if s.phase is not None:
            groups[(s.method, s.horizon, s.phase)].append(s)
    rows = []
    for h in cfg.horizons:
        for ph in ("all", *PHASES):
            for name in method_names:
                g = groups.get((name, h, ph))
                if not g:
                    continue
                err = [s.err_m for s in g]
                alt = [s.err_ft for s in g if s.err_ft is not None]
                inside = [s.inside95 for s in g if s.inside95 is not None]
                rows.append(
                    Row(
                        method=name,
                        horizon=h,
                        phase=ph,
                        n=len(g),
                        p50_m=float(np.median(err)),
                        p95_m=float(np.percentile(err, 95)),
                        along_p50_m=_median_abs([s.along_m for s in g if s.along_m is not None]),
                        cross_p50_m=_median_abs([s.cross_m for s in g if s.cross_m is not None]),
                        n_alt=len(alt),
                        alt_p50_ft=_median_abs(alt),
                        inside95=sum(inside) / len(inside) if inside else None,
                    )
                )
    return rows


def _rounded(v: object) -> object:
    if isinstance(v, float):
        return round(v, 3)
    return v


def report_json(
    scored: Scored, rows: Sequence[Row], cfg: EvalConfig, window: dict[str, float]
) -> dict[str, object]:
    """The report as JSON-ready data; unknown values left out."""
    return {
        "window": window,
        "config": {
            "horizons_s": list(cfg.horizons),
            "every_s": cfg.every_s,
            "max_truth_gap_s": cfg.max_truth_gap_s,
            "turn_deg_s": cfg.turn_deg_s,
            "climb_fpm": cfg.climb_fpm,
            "limits": asdict(cfg.limits),
        },
        "aircraft": scored.aircraft,
        "segments": scored.segments,
        "cases": scored.possible,
        "answered": {
            name: round(n / scored.possible, 3) if scored.possible else None
            for name, n in scored.answered.items()
        },
        "rows": [{k: _rounded(v) for k, v in asdict(r).items() if v is not None} for r in rows],
    }


def _cell(v: float | None, digits: int = 0) -> str:
    return "-" if v is None else f"{v:.{digits}f}"


def format_table(rows: Sequence[Row]) -> str:
    """A Markdown table of the rows."""
    lines = [
        "| horizon (s) | phase | method | cases | median (m) | 95 % (m) | along (m) | across (m) "
        "| altitude (ft) | inside 95 % |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        inside = "-" if r.inside95 is None else f"{100 * r.inside95:.0f} %"
        lines.append(
            f"| {r.horizon:g} | {r.phase} | {r.method} | {r.n} | {r.p50_m:.0f} | {r.p95_m:.0f} "
            f"| {_cell(r.along_p50_m)} | {_cell(r.cross_p50_m)} | {_cell(r.alt_p50_ft)} "
            f"| {inside} |"
        )
    return "\n".join(lines)
