"""Benign "hard negative" events: normal things aircraft do that may fool a detector.

Each event edits a flight plan (legs) or its emission (dropouts, weak reception,
integrity dips) and is recorded as a BenignEvent, never as a spoof.

Sources:
    Standard-rate (3 deg/s) and steeper turns, holding patterns, go-arounds:
    SKYbrary "Standard Rate Turn"; FAA Airplane Flying Handbook [S12].
    NIC/NACp drops during GNSS interference are real and benign: Liu, Lo, Walter,
    ION ITM 2022 [S14]. Dropouts and edge-of-coverage sparsity: dump1090 receiver
    behaviour, .planning/research/PITFALLS.md Pitfalls 7 and 12. Event list:
    02-CONTEXT.md D-50.
"""

from __future__ import annotations

from collections.abc import Sequence

from spoof_suite.sim.trajectory import STANDARD_RATE_DEG_S, Leg

EVENT_TYPES = (
    "turn",
    "steep_turn",
    "steep_climb",
    "steep_descent",
    "go_around",
    "holding",
    "dropout",
    "edge_of_coverage",
    "integrity_dip",
    "close_pair",
)
LEG_EVENTS = {"turn", "steep_turn", "steep_climb", "steep_descent", "go_around", "holding"}


def insert_legs(legs: Sequence[Leg], at_s: float, new: Sequence[Leg]) -> list[Leg]:
    """Insert new legs at at_s seconds after the flight start, splitting a leg if needed."""
    out: list[Leg] = []
    elapsed = 0.0
    inserted = False
    for leg in legs:
        if not inserted and elapsed + leg.duration_s > at_s:
            first = at_s - elapsed
            if first > 0:
                out.append(Leg(first, leg.turn_rate_deg_s, leg.vrate_fpm, leg.accel_kt_s))
            out.extend(new)
            rest = leg.duration_s - first
            if rest > 0:
                out.append(Leg(rest, leg.turn_rate_deg_s, leg.vrate_fpm, leg.accel_kt_s))
            inserted = True
        else:
            out.append(leg)
        elapsed += leg.duration_s
    if not inserted:
        out.extend(new)
    return out


def event_legs(kind: str, direction: float, alt_ft: float) -> list[Leg]:
    """The legs a maneuver adds. direction is +1 (right) or -1 (left)."""
    r = STANDARD_RATE_DEG_S
    if kind == "turn":
        return [Leg(30.0, turn_rate_deg_s=direction * r)]
    if kind == "steep_turn":
        return [Leg(36.0, turn_rate_deg_s=direction * 5.0)]
    if kind == "steep_climb":
        return [Leg(60.0, vrate_fpm=4000.0)]
    if kind == "steep_descent":
        return [Leg(min(60.0, max(10.0, (alt_ft - 2000.0) / 4000.0 * 60.0)), vrate_fpm=-4000.0)]
    if kind == "go_around":
        return [
            Leg(60.0, vrate_fpm=2500.0, accel_kt_s=0.5),
            Leg(60.0, turn_rate_deg_s=direction * r),
            Leg(60.0),
        ]
    if kind == "holding":
        return [
            Leg(60.0, turn_rate_deg_s=direction * r),
            Leg(60.0),
            Leg(60.0, turn_rate_deg_s=direction * r),
            Leg(60.0),
        ]
    raise ValueError(f"not a maneuver event: {kind}")
