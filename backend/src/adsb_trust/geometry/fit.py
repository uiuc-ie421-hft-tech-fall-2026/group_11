"""Where the second antenna is relative to the first, fitted from aircraft (Plan 16-02).

Model (``frame.py``): measured phase = 360 * b.u / wavelength + offset, wrapped, where ``u`` is the
direction to the aircraft from its claimed position and ``b`` (east, north, up, in metres) and
``offset`` (cables, electronics) are unknown.

Cost: sum of w * (1 - cos(residual)). For small residuals that is weighted least squares (as
Professor Lariviere suggested, 2026-12-16), but one message can add at most 2 w, so reflections
and wrong positions cannot drag the fit far. For a given ``b`` the best offset has a closed form,
and the fit quality is the length of the mean weighted phasor ``R`` (1: every message agrees).

The cost has a peak about every wavelength (0.275 m) in ``b``, so a local search alone would stop
at the nearest one. A grid over horizontal ``b`` at a step of a fraction of a wavelength finds the
candidates, in a few height layers (the antennas are mounted at about the same height); each is
refined in all three axes by Newton steps. The best and the best clearly
different one are both reported: if they are close, the data cannot tell them apart.

The site itself can be fitted too (``site=True``): moving it changes the direction to every
aircraft, by more for nearer ones. For an aircraft 30 km away, 100 m moves the expected phase by
about 15 degrees at a 3 m baseline, so the data pins the site down to tens of metres. Only east
and north are fitted; the height changes the elevation of distant aircraft too little.

Weights: a message with coherence c has a phase error of roughly sqrt((1 - c^2) / c^2) radians
(signal against noise from the coherence), so w = c^2 / (1 - c^2), capped.

Sources:
    Phase model: ``frame.py`` (Van Trees 2002, chapter 2). Cosine cost and mean resultant
    length: K. V. Mardia and P. E. Jupp, "Directional Statistics", Wiley, 2000 (von Mises
    likelihood). Coherence and phase error: G. C. Carter, "Coherence and time delay estimation",
    Proc. IEEE 75(2), 1987. Robust covariance (sandwich): P. J. Huber, "Robust Statistics",
    Wiley, 1981. Locating the antennas and the sources together from correspondences: Professor
    Lariviere's comparison with multiple-view geometry (2026-12-16); R. Hartley and A. Zisserman,
    "Multiple View Geometry in Computer Vision", 2nd ed., Cambridge, 2004 (bundle adjustment).
    Grid step, cap, candidate counts and step limits are our own choices.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from adsb_trust.geometry.frame import FT, WAVELENGTH_M, Vec, enu

K = 2 * math.pi / WAVELENGTH_M  # radians per metre
MAX_WEIGHT = 50.0
Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Samples:
    p: Floats  # (n, 3) aircraft east, north, up in metres from the assumed site
    phase: Floats  # (n,) radians
    w: Floats  # (n,) weights
    icao: tuple[str, ...]

    def __len__(self) -> int:
        return len(self.phase)

    def take(self, keep: NDArray[np.bool_] | NDArray[np.intp]) -> Samples:
        idx = np.flatnonzero(keep) if keep.dtype == bool else keep
        return Samples(self.p[idx], self.phase[idx], self.w[idx], tuple(self.icao[i] for i in idx))

    def directions(self, shift: Floats | None = None) -> tuple[Floats, Floats]:
        """Unit directions and ranges seen from the site moved by ``shift`` (east, north) m."""
        v = self.p if shift is None else self.p - np.array([shift[0], shift[1], 0.0])
        rng = np.linalg.norm(v, axis=1)
        return v / rng[:, None], rng


@dataclass(frozen=True)
class Fit:
    baseline_m: Vec
    offset_deg: float
    r: float  # mean resultant length, 0..1
    # best candidate at least half a wavelength away; None: every start ended at the best one
    runner_up_r: float | None
    runner_up_m: Vec | None
    stderr_m: Vec
    stderr_offset_deg: float
    samples: int
    site_shift_m: tuple[float, float] = (0.0, 0.0)  # east, north; zero unless fitted
    stderr_site_m: tuple[float, float] = (0.0, 0.0)

    @property
    def length_m(self) -> float:
        return math.sqrt(sum(x * x for x in self.baseline_m))

    @property
    def bearing_deg(self) -> float:
        """Direction from the first antenna to the second, clockwise from north."""
        return math.degrees(math.atan2(self.baseline_m[0], self.baseline_m[1])) % 360.0


def weight(coherence: float) -> float:
    c2 = min(coherence, 0.9999) ** 2
    return min(c2 / (1 - c2), MAX_WEIGHT)


def samples(
    rows: Iterable[dict[str, Any]],
    site: Vec,
    stream: str = "rx2",
    min_coherence: float = 0.8,
    ground: bool = False,
) -> Samples:
    """Rows of ``adsbt geometry measure`` with a position (and altitude, if airborne)."""
    p, ph, w, who = [], [], [], []
    for r in rows:
        if r.get("stream") != stream or "lat" not in r or r["coherence"] < min_coherence:
            continue
        if r.get("ground"):
            if not ground:
                continue
            h = site[2]
        elif "alt_ft" in r:
            h = r["alt_ft"] * FT
        else:
            continue  # no altitude: no direction
        v = enu(site, r["lat"], r["lon"], h)
        if math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2) < 1.0:
            continue
        p.append(v)
        ph.append(math.radians(r["phase_deg"]))
        w.append(weight(r["coherence"]))
        who.append(r["icao"])
    return Samples(
        np.array(p, dtype=float).reshape(-1, 3),
        np.array(ph, dtype=float),
        np.array(w, dtype=float),
        tuple(who),
    )


def quality(s: Samples, b: Floats, shift: Floats | None = None) -> tuple[Floats, Floats]:
    """R and the best offset (radians) for each row of ``b`` (m, 3)."""
    u, _ = s.directions(shift)
    z = s.w * np.exp(1j * s.phase)
    total = np.exp(-1j * K * (b @ u.T)) @ z
    return np.abs(total) / s.w.sum(), np.angle(total)


def residuals(
    s: Samples, b: Vec, offset_deg: float, shift: tuple[float, float] | None = None
) -> Floats:
    """Measured minus expected phase, radians in [-pi, pi)."""
    u, _ = s.directions(None if shift is None else np.array(shift))
    r = s.phase - K * (u @ np.array(b)) - math.radians(offset_deg)
    out: Floats = (r + math.pi) % (2 * math.pi) - math.pi
    return out


MAX_SITE_STEP_M = 200.0


def refine(
    s: Samples, theta0: Floats, site: bool = False, steps: int = 80
) -> tuple[Floats, Floats]:
    """Newton steps on the cosine cost.

    ``theta`` is (b east, b north, b up, offset rad, site east, site north). Returns theta and its
    robust covariance (only the fitted entries are non-zero).
    """
    theta = theta0.astype(float).copy()
    n = 6 if site else 4
    h = np.eye(n)
    j = np.zeros((len(s), n))
    for _ in range(steps):
        u, rng = s.directions(theta[4:6])
        r = s.phase - K * (u @ theta[:3]) - theta[3]
        j = np.column_stack([K * u, np.ones(len(s))])
        if site:
            across = theta[:3][None, :] - (u @ theta[:3])[:, None] * u  # part of b across u
            j = np.column_stack([j, -K * across[:, 0] / rng, -K * across[:, 1] / rng])
        h = j.T @ (j * (s.w * np.clip(np.cos(r), 0.05, None))[:, None])
        step = np.linalg.solve(
            h + 1e-9 * np.diag(np.diag(h)) + 1e-12 * np.eye(n), j.T @ (s.w * np.sin(r))
        )
        if site:
            step[4:] = np.clip(step[4:], -MAX_SITE_STEP_M, MAX_SITE_STEP_M)
        theta[:n] += step
        if np.max(np.abs(step[:3])) < 1e-6 and (not site or np.max(np.abs(step[4:])) < 1e-3):
            break
    u, _ = s.directions(theta[4:6])
    r = s.phase - K * (u @ theta[:3]) - theta[3]
    meat = j.T @ (j * ((s.w * np.sin(r)) ** 2)[:, None])
    inv = np.linalg.inv(h)
    cov = np.zeros((6, 6))
    cov[:n, :n] = inv @ meat @ inv
    return theta, cov


def grid(radius_m: float, step_m: float, up_m: float = 0.0, up_step_m: float = 0.1) -> Floats:
    """Points within ``radius_m`` horizontally, in layers from -up_m to +up_m."""
    x = np.arange(-radius_m, radius_m + step_m / 2, step_m)
    e, n = np.meshgrid(x, x)
    keep = e**2 + n**2 <= radius_m**2
    flat = np.column_stack([e[keep], n[keep]])
    layers = np.arange(-up_m, up_m + up_step_m / 2, up_step_m) if up_m > 0 else np.zeros(1)
    return np.vstack([np.column_stack([flat, np.full(len(flat), z)]) for z in layers])


def _score(s: Samples, theta: Floats) -> float:
    return float(quality(s, theta[None, :3], theta[4:6])[0][0])


def fit(
    s: Samples,
    radius_m: float = 5.0,
    up_m: float = 0.5,
    step_m: float | None = None,
    candidates: int = 20,
    site: bool = False,
    site_candidates: int = 5,
    max_grid_samples: int = 3000,
    seed: int = 0,
) -> Fit:
    if len(s) < 10:
        raise ValueError(f"only {len(s)} usable messages; need at least 10")
    step = step_m if step_m is not None else WAVELENGTH_M / 8
    few = s
    if len(s) > max_grid_samples:
        few = s.take(np.sort(np.random.default_rng(seed).choice(len(s), max_grid_samples, False)))
    g = grid(radius_m, step, up_m)
    r = np.concatenate([quality(few, g[i : i + 2000])[0] for i in range(0, len(g), 2000)])
    found: list[tuple[float, Floats, Floats]] = []
    starts: list[Floats] = []
    for i in np.argsort(-r):
        if len(starts) >= candidates:
            break
        if any(np.linalg.norm(g[i] - c) < WAVELENGTH_M / 2 for c in starts):
            continue  # same peak as one already kept
        starts.append(g[i])
        theta0 = np.zeros(6)
        theta0[:3] = g[i]
        theta0[3] = quality(s, g[i][None, :])[1][0]
        theta, cov = refine(s, theta0)
        found.append((_score(s, theta), theta, cov))
    found.sort(key=lambda c: -c[0])
    if site:
        moved = [refine(s, theta, site=True) for _, theta, _ in found[:site_candidates]]
        found = sorted(((_score(s, t), t, c) for t, c in moved), key=lambda c: -c[0])
    top = found[0]
    other = next(
        (c for c in found[1:] if np.linalg.norm(c[1][:3] - top[1][:3]) >= WAVELENGTH_M / 2), None
    )
    t, err = top[1], np.sqrt(np.clip(np.diag(top[2]), 0, None))
    return Fit(
        baseline_m=(float(t[0]), float(t[1]), float(t[2])),
        offset_deg=math.degrees(float(t[3])) % 360.0,
        r=top[0],
        runner_up_r=None if other is None else other[0],
        runner_up_m=None
        if other is None
        else (float(other[1][0]), float(other[1][1]), float(other[1][2])),
        stderr_m=(float(err[0]), float(err[1]), float(err[2])),
        stderr_offset_deg=math.degrees(float(err[3])),
        samples=len(s),
        site_shift_m=(float(t[4]), float(t[5])),
        stderr_site_m=(float(err[4]), float(err[5])),
    )
