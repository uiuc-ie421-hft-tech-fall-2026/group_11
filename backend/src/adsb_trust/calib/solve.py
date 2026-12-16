"""Antenna positions from arrival-time differences of parked aircraft.

For aircraft at p, reference antenna at 0 and unknown antenna at r, the extra time at the unknown
antenna is (|p - r| - |p|) / c plus the clock difference at that moment. Solved together, by
weighted least squares:

* r for every antenna: east, north, up;
* every antenna's clock difference: a line between knots, with a limit on how quickly its rate may
  change (one fixed delay when the antennas share a clock);
* a small horizontal correction per aircraft, because reported positions are a few metres off.
  Without it the error bars would be far too small. All antennas hear the same aircraft, so
  solving them together pins these corrections down; each extra antenna helps the others.

* a fixed delay error per antenna and aircraft: readsb stamps weak signals up to about 150 ns later
  than strong ones (measured in docs/calibration.md), and reflections near a gate do the same.

Each antenna is first solved alone from several starting points, then all are refined together.
Outliers such as reflections are down-weighted (Huber), and the timing error is estimated from the
data. Other positions that fit one antenna's data equally well are reported.

Height is the weak spot: parked aircraft all stand at about the same height, so the data hardly
changes when an antenna moves up or down, and a position below the ground fits as well as its
mirror image above. Give each antenna's height. Without it the error bars are only approximate.

Sources:
    Hyperbolic (time-difference) positioning and its linearised least-squares solution:
    W. H. Foy, "Position-Location Solutions by Taylor-Series Estimation", IEEE Trans. AES-12(2),
    1976. Damping: D. W. Marquardt, J. SIAM 11(2), 1963. Robust weights: P. J. Huber, "Robust
    Estimation of a Location Parameter", Ann. Math. Stat. 35(1), 1964. Solving receivers and
    imperfect reference points together is the idea of bundle adjustment: B. Triggs et al.,
    "Bundle Adjustment: A Modern Synthesis", 2000.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from adsb_trust.calib.geo import C_M_S, Vec
from adsb_trust.calib.inputs import CalibError

MIN_AIRCRAFT = 4  # east, north, up and clock
HUBER = 1.5
START_ROWS = 1500
START_SIGMA_M = 30.0
UP_SIGMA_M = 1000.0  # used when no height is given


@dataclass(frozen=True)
class SolveOptions:
    position_sigma_m: float = 10.0  # error of a parked aircraft's reported position
    path_sigma_s: float = 50e-9  # fixed timing error of one aircraft at one antenna
    clock_wander: float = 1e-9  # random walk of clock rate per root second
    knot_s: float = 10.0
    max_knots: int = 200
    shared_clock: bool = False
    max_sigma_m: float = 50.0  # larger error bars are called weak


@dataclass(frozen=True)
class Differences:
    """Arrival-time differences of one antenna. Per message: ``who`` sent it (row of ``places``),
    when (``t``, reference clock) and ``lag_s``, its arrival here minus at the reference."""

    who: NDArray[np.int64]
    t: Vec
    lag_s: Vec
    height: tuple[float, float] | None = None  # metres above the reference, and its error


@dataclass(frozen=True)
class Solution:
    enu: Vec
    cov: Vec  # 3 x 3, m^2
    timing_sigma_s: float
    aircraft: int
    messages: int
    weak: list[str]
    alternatives: list[Vec] = field(default_factory=list)

    @property
    def sigma(self) -> Vec:
        out: Vec = np.sqrt(np.diag(self.cov))
        return out


def check_enough(d: Differences) -> None:
    n = len(np.unique(d.who))
    if n < MIN_AIRCRAFT:
        raise CalibError(
            f"{n} parked aircraft heard by both antennas; at least {MIN_AIRCRAFT} needed"
        )


class _Antenna:
    """One antenna's data. Its parameters: r (3), clock knots, delay error per aircraft,
    then the shared aircraft corrections (2 each)."""

    def __init__(
        self, places: Vec, d: Differences, opt: SolveOptions, rows: NDArray[np.int64] | None = None
    ):
        take = slice(None) if rows is None else rows
        self.places, self.opt, self.height = places, opt, d.height
        self.who, self.t, self.y = d.who[take], d.t[take], d.lag_s[take] * C_M_S
        self.sigma = START_SIGMA_M
        span = float(np.ptp(d.t))
        n = 1 if opt.shared_clock else int(np.clip(np.ceil(span / opt.knot_s), 1, opt.max_knots))
        self.knots = (
            np.array([d.t.min()])
            if opt.shared_clock
            else np.linspace(d.t.min(), d.t.max() + 1e-6, n + 1)
        )
        self.paths = 3 + len(self.knots)  # where the delay errors start
        self.own = self.paths + len(places)
        self.clock = self._clock_rows()
        self.prior, self.prior_y = self._priors()

    def _clock_rows(self) -> Vec:
        rows = np.zeros((len(self.t), len(self.knots)))
        if len(self.knots) == 1:
            rows[:, 0] = 1.0
            return rows
        x = (self.t - self.knots[0]) / (self.knots[1] - self.knots[0])
        i = np.clip(x.astype(int), 0, len(self.knots) - 2)
        k = np.arange(len(self.t))
        rows[k, i], rows[k, i + 1] = 1 - (x - i), x - i
        return rows

    def _priors(self) -> tuple[Vec, Vec]:
        """Rows saying what is known before looking at the data, each scaled to unit error."""
        rows, want = [], []

        def add(entries: dict[int, float], value: float, sigma: float) -> None:
            row = np.zeros(self.own)
            for j, v in entries.items():
                row[j] = v / sigma
            rows.append(row)
            want.append(value / sigma)

        add({0: 1.0}, 0.0, 1e5)  # within about 100 km: only keeps the matrix solvable
        add({1: 1.0}, 0.0, 1e5)
        add({2: 1.0}, *(self.height or (0.0, UP_SIGMA_M)))
        if len(self.knots) > 2:
            step = self.knots[1] - self.knots[0]
            bend = max(C_M_S * self.opt.clock_wander * step**1.5, 1e-3)
            for j in range(3, self.paths - 2):
                add({j: 1.0, j + 1: -2.0, j + 2: 1.0}, 0.0, bend)
        for j in range(self.paths, self.own):
            add({j: 1.0}, 0.0, max(C_M_S * self.opt.path_sigma_s, 1e-3))
        return np.array(rows), np.array(want)

    def _rays(self, x: Vec) -> tuple[Vec, Vec, Vec]:
        q = self.places.copy()
        q[:, :2] += x[self.own :].reshape(-1, 2)
        to_r = q - x[:3]
        far_r = np.maximum(np.linalg.norm(to_r, axis=1), 1.0)
        far_0 = np.maximum(np.linalg.norm(q, axis=1), 1.0)
        return far_r - far_0, to_r / far_r[:, None], q / far_0[:, None]

    def residual(self, x: Vec) -> Vec:
        path = self._rays(x)[0] + x[self.paths : self.own]
        out: Vec = self.y - path[self.who] - self.clock @ x[3 : self.paths]
        return out

    def cost(self, x: Vec) -> float:
        z = np.abs(self.residual(x)) / self.sigma
        data = np.where(z < HUBER, z**2, 2 * HUBER * z - HUBER**2).sum()
        return float(data + ((self.prior_y - self.prior @ x[: self.own]) ** 2).sum())

    def normal(self, x: Vec) -> tuple[Vec, Vec]:
        res = self.residual(x)
        _, u_r, u_0 = self._rays(x)
        jac = np.zeros((len(self.y), len(x)))
        jac[:, :3] = -u_r[self.who]
        jac[:, 3 : self.paths] = self.clock
        rows = np.arange(len(self.y))
        jac[rows, self.paths + self.who] = 1.0
        for axis in (0, 1):
            jac[rows, self.own + 2 * self.who + axis] = (u_r - u_0)[self.who, axis]
        w = np.minimum(1.0, HUBER * self.sigma / np.maximum(np.abs(res), 1e-12)) / self.sigma**2
        hess: Vec = (jac * w[:, None]).T @ jac
        grad: Vec = jac.T @ (w * res)
        hess[: self.own, : self.own] += self.prior.T @ self.prior
        grad[: self.own] += self.prior.T @ (self.prior_y - self.prior @ x[: self.own])
        return hess, grad

    def estimate_sigma(self, x: Vec, floor: float) -> float:
        """Scatter without outliers. The median alone is coarse: times come in whole ticks."""
        res = np.abs(self.residual(x))
        rough = max(float(1.4826 * np.median(res)), floor)
        return max(float(np.sqrt(np.mean(res[res < 3.5 * rough] ** 2))), floor)


class _System:
    """Antennas solved together. Parameters: aircraft corrections, then each antenna's own."""

    def __init__(self, antennas: Sequence[_Antenna]):
        self.antennas = antennas
        opt = antennas[0].opt
        self.shared = 2 * len(antennas[0].places)
        self.weight = 1 / opt.position_sigma_m**2
        self.index, at = [], self.shared
        for a in antennas:
            self.index.append(np.r_[at : at + a.own, 0 : self.shared])
            at += a.own
        self.size = at

    def start(self, places: Sequence[Vec]) -> Vec:
        x = np.zeros(self.size)
        for a, ix, r in zip(self.antennas, self.index, places, strict=True):
            x[ix[:3]] = r
            x[ix[3 : a.paths]] = np.median(a.residual(x[ix]))
        return x

    def r(self, x: Vec, k: int = 0) -> Vec:
        out: Vec = x[self.index[k][:3]].copy()
        return out

    def cost(self, x: Vec) -> float:
        own = sum(a.cost(x[ix]) for a, ix in zip(self.antennas, self.index, strict=True))
        return own + self.weight * float((x[: self.shared] ** 2).sum())

    def normal(self, x: Vec) -> tuple[Vec, Vec]:
        hess, grad = np.zeros((self.size, self.size)), np.zeros(self.size)
        for a, ix in zip(self.antennas, self.index, strict=True):
            h, g = a.normal(x[ix])
            hess[np.ix_(ix, ix)] += h
            grad[ix] += g
        d = np.arange(self.shared)
        hess[d, d] += self.weight
        grad[d] -= self.weight * x[d]
        return hess, grad

    def fit(self, x: Vec, steps: int = 60) -> tuple[Vec, float]:
        """Damped Gauss-Newton; never returns something worse than it was given."""
        damp, cost = 1e-3, self.cost(x)
        for _ in range(steps):
            hess, grad = self.normal(x)
            while True:
                dx = np.linalg.solve(hess + damp * np.diag(np.diag(hess)), grad)
                new = self.cost(x + dx)
                if new <= cost or damp > 1e9:
                    break
                damp *= 10
            if new > cost:
                break
            done = cost - new < 1e-7 * (1 + cost) and np.abs(dx).max() < 0.01
            x, cost, damp = x + dx, new, max(damp / 10, 1e-12)
            if done:
                break
        return x, cost

    def covariance(self, x: Vec) -> Vec:
        out: Vec = np.linalg.inv(self.normal(x)[0])
        return out


def _search(scout: _System, ground: float) -> list[tuple[float, Vec]]:
    """Positions reached from a grid of starting points, best first."""
    height = scout.antennas[0].height
    up = height[0] if height else 0.0
    found: list[tuple[float, Vec]] = []
    for e in (0.0, -3000.0, 3000.0, -15000.0, 15000.0):
        for n in (0.0, -3000.0, 3000.0, -15000.0, 15000.0):
            x, cost = scout.fit(scout.start([np.array([e, n, up])]))
            r = scout.r(x)
            if r[2] < ground:  # mirror image under the ground
                r[2] = 2 * ground - r[2]
                x, cost = scout.fit(scout.start([r]))
            found.append((cost, scout.r(x)))
    found.sort(key=lambda f: f[0])
    return found


def _alternatives(
    scout: _System, found: list[tuple[float, Vec]], best: Vec, ground: float
) -> list[Vec]:
    """Other positions that fit this antenna's data as well (chi-square, 3 sigma, 3 axes)."""
    x, cost = scout.fit(scout.start([best]))
    err = 5 * np.sqrt(np.diag(scout.covariance(x))[scout.index[0][:3]]) + 50.0
    limit = cost + 14.2
    out: list[Vec] = []
    for _, r in found:
        x, cost = scout.fit(scout.start([r]))
        z = scout.r(x)
        known = any(bool(np.all(np.abs(z - s) < err)) for s in (best, *out))
        if cost < limit and not known and z[2] >= ground:
            out.append(z)
    return out


def solve(
    places: Vec,
    data: Sequence[Differences],
    options: SolveOptions | None = None,
    *,
    tick_s: float = 1 / 12e6,
) -> list[Solution]:
    """Positions of all antennas. ``places``: aircraft, ENU metres from the reference."""
    opt = options or SolveOptions()
    for d in data:
        check_enough(d)
    floor = tick_s * C_M_S / 2
    ground = float(np.mean(places[:, 2]))
    scouts, searches = [], []
    for d in data:
        rows = np.random.default_rng(0).permutation(len(d.t))[:START_ROWS]
        scouts.append(_System([_Antenna(places, d, opt, rows)]))
        searches.append(_search(scouts[-1], ground))

    system = _System([_Antenna(places, d, opt) for d in data])
    x = system.start([found[0][1] for found in searches])
    for _ in range(8):
        x, _ = system.fit(x)
        new = [
            a.estimate_sigma(x[ix], floor)
            for a, ix in zip(system.antennas, system.index, strict=True)
        ]
        settled = all(
            abs(s - a.sigma) < 0.02 * a.sigma for s, a in zip(new, system.antennas, strict=True)
        )
        for a, s in zip(system.antennas, new, strict=True):
            a.sigma = s
        if settled:
            break
    everything = system.covariance(x)
    out = []
    for k, (d, a) in enumerate(zip(data, system.antennas, strict=True)):
        r, ix = system.r(x, k), system.index[k][:3]
        cov = everything[np.ix_(ix, ix)]
        scouts[k].antennas[0].sigma = a.sigma
        sd = np.sqrt(np.diag(cov))
        weak = [n for n, v in zip(("east", "north", "up"), sd, strict=True) if v > opt.max_sigma_m]
        others = _alternatives(scouts[k], searches[k], r, ground)
        out.append(Solution(r, cov, a.sigma / C_M_S, len(np.unique(d.who)), len(d.t), weak, others))
    return out
