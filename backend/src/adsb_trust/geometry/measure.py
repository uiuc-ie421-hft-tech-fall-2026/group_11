"""Every message measured on every antenna, with where the aircraft says it was (Plan 16-01).

One output row per message and compared stream. Unknown values are left out of the row.

Sources: none needed beyond the modules it joins (``drift/measure.py``, ``positions.py``).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from adsb_trust.drift.config import DriftConfig
from adsb_trust.drift.measure import MeasureStats, messages, type_code
from adsb_trust.geometry.positions import Located, Positioner

GOOD_COHERENCE = 0.9


@dataclass
class Summary:
    rows: int = 0
    located: int = 0  # rows with a position
    own: int = 0  # rows whose position came from the message itself
    coherent: int = 0  # rows with coherence of at least GOOD_COHERENCE
    aircraft: set[str] = field(default_factory=set)

    def add(self, row: dict[str, Any]) -> None:
        self.rows += 1
        self.aircraft.add(row["icao"])
        if "lat" in row:
            self.located += 1
            self.own += row["position"] == "own"
        self.coherent += row["coherence"] >= GOOD_COHERENCE


def rows(item: Located) -> list[dict[str, Any]]:
    m, fix = item.message, item.fix
    base: dict[str, Any] = {"t": round(m.t, 6), "icao": m.icao}
    tc = type_code(m.payload)
    if tc is not None:
        base["tc"] = tc
    if m.level_db is not None:
        base["level_db"] = round(m.level_db, 2)
    if fix is not None:
        base |= {"lat": round(fix.lat, 6), "lon": round(fix.lon, 6)}
        if fix.alt_ft is not None:
            base["alt_ft"] = round(fix.alt_ft)
        if fix.ground:
            base["ground"] = True
        base["position"] = "own" if item.own else "interpolated"
    out = []
    for name, d in sorted(m.differences.items()):
        out.append(
            base
            | {
                "stream": name,
                "phase_deg": round(d.phase_deg, 3),
                "gain_db": round(d.gain_db, 3),
                "time_ns": round(d.time_ns, 3),
                "coherence": round(d.coherence, 4),
            }
        )
    return out


def measure(
    cfg: DriftConfig, stats: MeasureStats | None = None, speed: float | None = None
) -> Iterator[dict[str, Any]]:
    """Rows in the order their positions are settled (roughly time order, per aircraft exact)."""
    pos = Positioner(cfg.location)
    for m in messages(cfg, stats, speed, everything=True):
        for item in pos.add(m):
            yield from rows(item)
    for item in pos.finish():
        yield from rows(item)
