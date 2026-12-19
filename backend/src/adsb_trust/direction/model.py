"""The fitted antennas (``adsbt geometry fit``), and the phase they expect from a claimed position.

Rows of ``adsbt geometry measure`` become arrays: one entry per message that has a usable claimed
position (airborne with an altitude, coherence high enough).

Real antennas and the building around them turn the phase by an amount that depends on the
direction the wave comes from, which the plane-wave model leaves out. On our recording some
directions were off by a steady 90 to 150 degrees. ``Correction`` learns that turn from honest
aircraft as a smooth function of azimuth (Fourier terms) and elevation (powers), fitted to the
unit phasors of the residuals by ridge-regularised least squares.

Sources: phase model and frame: ``geometry/frame.py``; the fit: ``geometry/fit.py``.
    Direction-dependent array calibration from sources of opportunity: B. P. Ng and C. M. S.
    See, "Sensor-array calibration using a maximum-likelihood approach", IEEE Trans. Antennas
    Propag. 44(6), 1996; H. L. Van Trees, "Optimum Array Processing", 2002, chapter 2 (array
    perturbations). Ridge regression: A. E. Hoerl and R. W. Kennard, Technometrics 12(1), 1970.
    The size of the correction (none, or Fourier order 4, 8 or 12) is chosen by two-fold
    cross-validation over aircraft (M. Stone, J. R. Stat. Soc. B 36(2), 1974), so that a sparse
    sky does not get a correction that only fits its own noise.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from adsb_trust.geometry.frame import FT, WAVELENGTH_M, Vec, enu

Floats = NDArray[np.float64]


def _basis(p: Floats, order: int, el_terms: int) -> NDArray[np.complex128]:
    az = np.arctan2(p[:, 0], p[:, 1])
    el10 = np.degrees(np.arctan2(p[:, 2], np.hypot(p[:, 0], p[:, 1]))) / 10.0
    cols = []
    for k in range(-order, order + 1):
        e = np.exp(1j * k * az)
        cols += [e * el10**m for m in range(el_terms + 1)]
    out: NDArray[np.complex128] = np.column_stack(cols)
    return out


@dataclass(frozen=True)
class Correction:
    """Extra phase by direction: angle of sum(coef * exp(j k az) * (el / 10 deg)^m)."""

    order: int
    el_terms: int
    coef: tuple[complex, ...]

    def deg(self, p: Floats) -> Floats:
        out: Floats = np.degrees(
            np.angle(_basis(p, self.order, self.el_terms) @ np.array(self.coef))
        )
        return out

    def to_json(self) -> dict[str, Any]:
        return {
            "order": self.order,
            "el_terms": self.el_terms,
            "coef": [[round(c.real, 6), round(c.imag, 6)] for c in self.coef],
        }

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Correction:
        return cls(int(d["order"]), int(d["el_terms"]), tuple(complex(a, b) for a, b in d["coef"]))


@dataclass(frozen=True)
class Antennas:
    site: Vec  # the reference antenna: lat, lon, height in m
    baseline_m: Vec  # east, north, up from the reference antenna to the other one
    offset_deg: float
    stream: str = "rx2"
    correction: Correction | None = None

    @classmethod
    def from_fit(cls, path: Path) -> Antennas:
        """Read ``adsbt geometry fit --out``; the fitted site is used, at the assumed height."""
        got = json.loads(path.read_text(encoding="utf-8"))
        a = got["all"]
        site = (float(a["site"][0]), float(a["site"][1]), float(got["assumed_site"][2]))
        b = a["baseline_m"]
        return cls(
            site, (float(b[0]), float(b[1]), float(b[2])), float(a["offset_deg"]), got["stream"]
        )

    def expected_deg(self, p: Floats) -> Floats:
        """Expected phase for aircraft at east-north-up ``p`` (n, 3), wrapped to [-180, 180)."""
        u = p / np.linalg.norm(p, axis=1)[:, None]
        ph = 360.0 * (u @ np.array(self.baseline_m)) / WAVELENGTH_M + self.offset_deg
        if self.correction is not None:
            ph = ph + self.correction.deg(p)
        out: Floats = (ph + 180.0) % 360.0 - 180.0
        return out


def wrap(x: Floats) -> Floats:
    out: Floats = (x + 180.0) % 360.0 - 180.0
    return out


@dataclass(frozen=True)
class Track:
    """Usable messages of all aircraft, sorted by aircraft then time."""

    icao: NDArray[np.str_]
    t: Floats
    p: Floats  # (n, 3) claimed position, east-north-up from the site, metres
    phase: Floats  # measured, degrees
    level: Floats  # dB full scale on the reference stream; nan if unknown

    def __len__(self) -> int:
        return len(self.t)

    @property
    def range_km(self) -> Floats:
        out: Floats = np.linalg.norm(self.p, axis=1) / 1000.0
        return out

    def take(self, keep: NDArray[np.bool_]) -> Track:
        return Track(
            self.icao[keep], self.t[keep], self.p[keep], self.phase[keep], self.level[keep]
        )

    def aircraft(self) -> list[tuple[str, slice]]:
        """Each aircraft's messages, in time order."""
        out = []
        start = 0
        for i in range(1, len(self.t) + 1):
            if i == len(self.t) or self.icao[i] != self.icao[start]:
                out.append((str(self.icao[start]), slice(start, i)))
                start = i
        return out


def track(rows: Iterable[dict[str, Any]], ant: Antennas, min_coherence: float = 0.8) -> Track:
    keep = []
    for r in rows:
        if r.get("stream") != ant.stream or r.get("ground") or "alt_ft" not in r:
            continue
        if "lat" not in r or r["coherence"] < min_coherence:
            continue
        p = enu(ant.site, r["lat"], r["lon"], r["alt_ft"] * FT)
        if math.sqrt(p[0] ** 2 + p[1] ** 2 + p[2] ** 2) < 1.0:
            continue
        keep.append((r["icao"], r["t"], p, r["phase_deg"], r.get("level_db", math.nan)))
    keep.sort(key=lambda k: (k[0], k[1]))
    return Track(
        np.array([k[0] for k in keep], dtype=str),
        np.array([k[1] for k in keep], dtype=float),
        np.array([k[2] for k in keep], dtype=float).reshape(-1, 3),
        np.array([k[3] for k in keep], dtype=float),
        np.array([k[4] for k in keep], dtype=float),
    )


def fit_correction(
    ant: Antennas, tr: Track, order: int = 12, el_terms: int = 2, ridge: float = 1e-3
) -> Antennas:
    """``ant`` with a direction-dependent correction learned from the honest track ``tr``."""
    plain = replace(ant, correction=None)
    if len(tr) == 0:
        raise ValueError("no messages to learn the correction from")
    z = np.exp(1j * np.radians(tr.phase - plain.expected_deg(tr.p)))
    a = _basis(tr.p, order, el_terms)
    lhs = a.conj().T @ a + ridge * len(z) * np.eye(a.shape[1])
    coef = np.linalg.solve(lhs, a.conj().T @ z)
    return replace(ant, correction=Correction(order, el_terms, tuple(complex(c) for c in coef)))


ORDERS = (0, 4, 8, 12)


def _score(ant: Antennas, tr: Track) -> float:
    return float(np.mean(np.cos(np.radians(tr.phase - ant.expected_deg(tr.p)))))


def choose_correction(ant: Antennas, tr: Track, orders: tuple[int, ...] = ORDERS) -> Antennas:
    """The correction that does best on aircraft it was not learned from (or none).

    Two folds by the second-lowest address bit (the lowest one already splits development and
    test aircraft); order 0 means no correction.
    """
    fold = np.array([(int(a, 16) >> 1) % 2 == 1 for a in tr.icao], dtype=bool)
    plain = replace(ant, correction=None)
    best, best_score = 0, -math.inf
    for order in orders:
        total = 0.0
        for train in (fold, ~fold):
            learn, check = tr.take(train), tr.take(~train)
            if len(learn) == 0 or len(check) == 0:
                total = -math.inf
                break
            a = plain if order == 0 else fit_correction(plain, learn, order=order)
            total += _score(a, check)
        if total > best_score:
            best, best_score = order, total
    return plain if best == 0 else fit_correction(plain, tr, order=best)
