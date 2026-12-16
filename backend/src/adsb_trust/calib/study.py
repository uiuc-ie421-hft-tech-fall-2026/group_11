"""How accurate can it be? Repeats the simulation with different luck and counts.

Sources: none needed (runs this package's simulator and solver). The cases are our own choice.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from adsb_trust.calib.inputs import AntennaInput, CalibConfig
from adsb_trust.calib.run import calibrate, errors_against
from adsb_trust.calib.sim import HEIGHT_ERROR_M, ORD, SimConfig, ring_of_gates, scenario, simulate

_NOWHERE = Path()  # captures are passed in memory


def _base(name: str, gates: int = 12, **changes: object) -> Callable[[int], SimConfig]:
    defaults: dict[str, object] = {"seconds": 300.0, "position_error_m": 10.0}

    def build(seed: int) -> SimConfig:
        return replace(scenario(name, gates, seed), **(defaults | changes))  # type: ignore[arg-type]

    return build


def _two_antennas(seed: int) -> SimConfig:
    cfg = _base("airport")(seed)
    return replace(cfg, antennas=cfg.antennas[:2])


def _one_airport(seed: int) -> SimConfig:
    return replace(_base("downtown")(seed), gates=tuple(ring_of_gates(ORD, 12, seed)))


def _roof(seed: int) -> SimConfig:
    cfg = _base("airport", shared_clock=True)(seed)
    places = [(0.0, 0.0, 0.0), (20.0, 0.0, 0.0), (0.0, 20.0, 0.0), (20.0, 20.0, 0.0)]
    ants = tuple(replace(a, enu_m=p) for a, p in zip(cfg.antennas, places, strict=True))
    return replace(cfg, antennas=ants)


CASES: dict[str, Callable[[int], SimConfig]] = {
    "Airport, 12 gates, 4 antennas (base case)": _base("airport"),
    "Airport, 6 gates": _base("airport", 6),
    "Airport, 30 gates": _base("airport", 30),
    "Airport, only 2 antennas": _two_antennas,
    "Airport, aircraft positions good to 3 m, not 10 m": _base("airport", position_error_m=3.0),
    "Airport, 200 ns random timing error, not 50 ns": _base("airport", timing_noise_s=200e-9),
    "Airport, no fixed path error": _base("airport", path_error_s=0.0),
    "Airport, all receivers on one clock": _base("airport", shared_clock=True),
    "Airport, 15 minutes, not 5": _base("airport", seconds=900.0),
    "Antennas 20 m apart on one roof, one clock": _roof,
    "Downtown, 12 gates at O'Hare and Midway": _base("downtown"),
    "Downtown, 30 gates": _base("downtown", 30),
    "Downtown, gates at O'Hare only": _one_airport,
}


@dataclass(frozen=True)
class Row:
    case: str
    median_m: float
    p90_m: float
    predicted_m: float  # median of the solver's own horizontal error bars
    within_2_sigma: float  # share of east and north errors; 0.95 is ideal
    failed: int
    solved: int


def run_case(name: str, build: Callable[[int], SimConfig], seeds: Sequence[int]) -> Row:
    horizontal, predicted, inside, failed = [], [], [], 0
    for seed in seeds:
        cfg = build(seed)
        sim = simulate(cfg)
        ref, *others = cfg.antennas
        rng = np.random.default_rng([seed, 4])
        known = CalibConfig(
            AntennaInput(ref.name, _NOWHERE),
            *cfg.reference,
            tuple(
                AntennaInput(
                    a.name,
                    _NOWHERE,
                    cfg.reference[2] + a.enu_m[2] + rng.normal(0.0, HEIGHT_ERROR_M),
                    HEIGHT_ERROR_M,
                )
                for a in others
            ),
            cfg.ground_alt_m,
            cfg.shared_clock,
        )
        report = calibrate(known, sim.captures)
        errors = errors_against(report, sim.truth)
        for a in report["antennas"]:
            if a["status"] == "failed":
                failed += 1
                continue
            e, s = np.array(errors[a["name"]][:2]), np.array(a["sigma_enu_m"][:2])
            horizontal.append(float(np.hypot(*e)))
            predicted.append(float(np.hypot(*s)))
            inside += list(np.abs(e) < 2 * s)
    if not horizontal:
        raise ValueError(f"{name}: no antenna could be solved")
    return Row(
        name,
        float(np.median(horizontal)),
        float(np.percentile(horizontal, 90)),
        float(np.median(predicted)),
        float(np.mean(inside)),
        failed,
        len(horizontal),
    )


HEADER = (
    "| Case | Median error | 90% below | Solver's own estimate | Within 2 sigma | Solved |\n"
    "|------|---:|---:|---:|---:|---:|"
)


def line(r: Row) -> str:
    return (
        f"| {r.case} | {r.median_m:.0f} m | {r.p90_m:.0f} m | {r.predicted_m:.0f} m "
        f"| {100 * r.within_2_sigma:.0f}% | {r.solved}/{r.solved + r.failed} |"
    )
