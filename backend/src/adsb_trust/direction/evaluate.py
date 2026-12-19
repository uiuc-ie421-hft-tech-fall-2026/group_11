"""How often the checks flag honest aircraft, and how often they catch made-up fakes (Plan 17-01).

No real attack is recorded (we only receive), so fakes are made from real messages, keeping
their real noise, reflections and errors:

- ``rotate``: the claimed position is turned around the site by an angle, so the signal comes from
  somewhere else than claimed (an altered or ghost track sent from a moving transmitter).
- ``ground``: the phase is replaced by the one a transmitter on the ground at a fixed place would
  give, plus the message's own real error; the claimed track is unchanged (a ghost or altered
  track sent from one spot). For signal strength, the level becomes a fixed one plus the real
  spread.

Every aircraft is checked every 10 s on its past ``window_s`` (as in Phase 15). Two rates are
reported: per check, and per aircraft (flagged at least once within so many seconds of its first
message). Settings are chosen on aircraft with odd addresses (false alarms per check at most
``max_false_alarm``, then the most fake aircraft caught within 120 s) and reported on even ones.
The direction correction is also learned (and its size chosen) on the odd ones only.

Sources:
    Attack types: the parked suite's catalog (``SpoofingTestSuite/docs``; ghost, altered path)
    and Strohmeier, Lenders, Martinovic, CPSS 2015 (single ground transmitter). Development and
    test split by address: Phase 15 (``predict/evaluate.py``). The rest is our own.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from adsb_trust.direction.check import Settings, verdict, window
from adsb_trust.direction.model import Antennas, Floats, Track, choose_correction, wrap
from adsb_trust.direction.strength import PathLoss, fit_path_loss

EVERY_S = 10.0
ELAPSED_S = (10.0, 30.0, 60.0, 120.0)
CAUGHT_BY_S = (60.0, 120.0, 300.0)
WINDOWS_S = (30.0, 60.0, 120.0)
MIN_RANGES_KM = (0.0, 10.0, 20.0, 30.0)

Check = tuple[str, float, bool]  # aircraft, seconds since its first message, flagged


@dataclass(frozen=True)
class Attack:
    name: str
    kind: str  # "rotate" or "ground"
    angle_deg: float = 0.0  # rotate: how far the claim is turned
    distance_km: float = 0.0  # ground: transmitter distance from the site
    bearing_deg: float = 0.0  # ground: transmitter direction


ATTACKS = (
    Attack("claim turned 2 deg", "rotate", angle_deg=2.0),
    Attack("claim turned 10 deg", "rotate", angle_deg=10.0),
    Attack("claim turned 90 deg", "rotate", angle_deg=90.0),
    Attack("ground transmitter 2 km", "ground", distance_km=2.0, bearing_deg=200.0),
    Attack("ground transmitter 15 km", "ground", distance_km=15.0, bearing_deg=300.0),
)


def residuals(ant: Antennas, tr: Track) -> Floats:
    return wrap(tr.phase - ant.expected_deg(tr.p))


def attacked(ant: Antennas, tr: Track, a: Attack) -> Floats:
    """Residuals the check would see if the aircraft were the fake ``a``."""
    honest = residuals(ant, tr)
    if a.kind == "rotate":
        c, s = math.cos(math.radians(a.angle_deg)), math.sin(math.radians(a.angle_deg))
        p = tr.p.copy()
        p[:, 0], p[:, 1] = c * tr.p[:, 0] + s * tr.p[:, 1], -s * tr.p[:, 0] + c * tr.p[:, 1]
        return wrap(tr.phase - ant.expected_deg(p))
    if a.kind == "ground":
        b = math.radians(a.bearing_deg)
        d = a.distance_km * 1e3
        where = np.array([[d * math.sin(b), d * math.cos(b), 0.0]])
        sent = ant.expected_deg(where)[0] + honest  # the transmitter's phase, with the real error
        return wrap(sent - ant.expected_deg(tr.p))
    raise ValueError(f"unknown attack kind {a.kind!r}")


def _each_check(tr: Track, s: Settings) -> list[tuple[str, float, slice, slice]]:
    """(aircraft, elapsed, its messages, the window within them) every EVERY_S."""
    out = []
    for icao, sl in tr.aircraft():
        t = tr.t[sl]
        at = t[0] + EVERY_S
        while at <= t[-1]:
            out.append((icao, at - t[0], sl, window(t, at, s.window_s)))
            at += EVERY_S
    return out


def direction_scores(tr: Track, res: Floats, s: Settings) -> list[tuple[str, float, float | None]]:
    """(aircraft, elapsed, score) for every check; score None when the check is ``unknown``."""
    rng = tr.range_km
    out = []
    for icao, e, sl, w in _each_check(tr, s):
        v = verdict(res[sl][w], rng[sl][w], s)
        out.append((icao, e, None if v.state == "unknown" else v.score))
    return out


def flagged(scores: Sequence[tuple[str, float, float | None]], min_score: float) -> list[Check]:
    return [(a, e, sc < min_score) for a, e, sc in scores if sc is not None]


def summary(checks: Sequence[Check], all_checks: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"checks": len(checks)}
    if all_checks:
        out["judged"] = round(len(checks) / all_checks, 4)
    out["flagged"] = round(sum(f for _, _, f in checks) / len(checks), 4) if checks else None
    for e in ELAPSED_S:
        got = [f for _, el, f in checks if abs(el - e) < 1e-6]
        out[f"flagged_after_{e:g}s"] = round(sum(got) / len(got), 4) if got else None
    first: dict[str, float] = {}
    for a, el, f in checks:
        if f:
            first[a] = min(first.get(a, math.inf), el)
    seen: dict[str, float] = {}
    for a, el, _ in checks:
        seen[a] = min(seen.get(a, math.inf), el)
    for by in CAUGHT_BY_S:
        judged = [a for a, el in seen.items() if el <= by]
        caught = [a for a in judged if first.get(a, math.inf) <= by]
        out[f"aircraft_flagged_by_{by:g}s"] = (
            round(len(caught) / len(judged), 4) if judged else None
        )
    out["aircraft"] = len(seen)
    return out


def choose(
    ant: Antennas,
    tr: Track,
    attacks: Sequence[Attack],
    base: Settings | None = None,
    max_false_alarm: float = 0.01,
    windows_s: Sequence[float] = WINDOWS_S,
    min_ranges_km: Sequence[float] = MIN_RANGES_KM,
) -> Settings:
    """Window, nearest judged distance and score limit: false alarms per check at most
    ``max_false_alarm`` on the honest ``tr``, then the most fake aircraft caught within 120 s."""
    b = base or Settings()
    honest = residuals(ant, tr)
    fakes = [attacked(ant, tr, a) for a in attacks]
    best: tuple[float, float, Settings] | None = None
    for w in windows_s:
        for near in min_ranges_km:
            s = replace(b, window_s=w, min_range_km=near)
            got = [sc for _, _, sc in direction_scores(tr, honest, s) if sc is not None]
            if not got:
                continue
            # the highest limit that still lets all but max_false_alarm honest checks pass
            s = replace(s, min_score=float(np.quantile(got, max_false_alarm, method="lower")))
            caught = [
                summary(flagged(direction_scores(tr, f, s), s.min_score))[
                    "aircraft_flagged_by_120s"
                ]
                or 0.0
                for f in fakes
            ]
            key = (float(np.mean(caught)) if caught else 0.0, len(got))
            if best is None or key > best[:2]:
                best = (*key, s)
    if best is None:
        raise ValueError("no aircraft with enough messages to choose settings")
    return best[2]


def odd(tr: Track) -> np.ndarray:
    return np.array([int(a, 16) % 2 == 1 for a in tr.icao], dtype=bool)


def excess_medians(
    pl: PathLoss, tr: Track, levels: Floats, s: Settings
) -> list[tuple[str, float, float]]:
    """(aircraft, elapsed, median excess in dB) for checks with enough messages with a level."""
    excess = pl.excess_db(tr.range_km, levels)
    out = []
    for icao, e, sl, w in _each_check(tr, s):
        x = excess[sl][w]
        x = x[np.isfinite(x)]
        if len(x) >= s.min_messages:
            out.append((icao, e, float(np.median(x))))
    return out


def evaluate(
    ant: Antennas,
    tr: Track,
    base: Settings | None = None,
    attacks: Sequence[Attack] = ATTACKS,
    max_false_alarm: float = 0.01,
    correct: bool = True,
) -> dict[str, Any]:
    dev, test = tr.take(odd(tr)), tr.take(~odd(tr))
    plain = ant
    if correct:
        ant = choose_correction(ant, dev)
    s = choose(ant, dev, attacks, base, max_false_alarm)

    def median_abs(a: Antennas) -> float:
        return round(float(np.median(np.abs(residuals(a, test)))), 2)

    def report(res: Floats) -> dict[str, Any]:
        scores = direction_scores(test, res, s)
        return summary(flagged(scores, s.min_score), len(scores))

    result: dict[str, Any] = {
        "aircraft": {"chosen_on": len(dev.aircraft()), "reported_on": len(test.aircraft())},
        "messages": {"chosen_on": len(dev), "reported_on": len(test)},
        "direction": {
            "settings": {
                "window_s": s.window_s,
                "min_score": round(s.min_score, 4),
                "min_range_km": s.min_range_km,
                "min_messages": s.min_messages,
                "max_false_alarm": max_false_alarm,
                "direction_correction": 0 if ant.correction is None else ant.correction.order,
            },
            "median_abs_residual_deg": {"plain_model": median_abs(plain), "used": median_abs(ant)},
            "correction": None if ant.correction is None else ant.correction.to_json(),
            "honest": report(residuals(ant, test)),
            "fakes": {a.name: report(attacked(ant, test, a)) for a in attacks},
        },
    }
    if np.isfinite(tr.level).sum() >= 3:
        pl = fit_path_loss(dev.range_km, dev.level)
        dev_excess = [x for _, _, x in excess_medians(pl, dev, dev.level, s)]
        limit = float(np.quantile(dev_excess, 1 - max_false_alarm)) if dev_excess else math.inf
        spread = pl.excess_db(test.range_km, test.level)
        loud, typical = (float(x) for x in np.nanquantile(test.level, [0.95, 0.5]))

        def loud_checks(levels: Floats) -> dict[str, Any]:
            return summary([(a, e, x > limit) for a, e, x in excess_medians(pl, test, levels, s)])

        result["strength"] = {
            "path_loss": {
                "p0_db_at_1km": round(pl.p0_db, 2),
                "exponent": round(pl.exponent, 3),
                "spread_db": round(pl.spread_db, 2),
            },
            "max_excess_db": round(limit, 2),
            "honest": loud_checks(test.level),
            "fakes": {
                f"fixed transmitter, loud ({loud:.1f} dB)": loud_checks(loud + spread),
                f"fixed transmitter, typical ({typical:.1f} dB)": loud_checks(typical + spread),
            },
        }
    return result
