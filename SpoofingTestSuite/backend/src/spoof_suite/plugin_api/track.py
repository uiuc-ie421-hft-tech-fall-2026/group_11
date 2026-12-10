"""Read-only view of what is known about one track (one aircraft, as the host sees it).

``track_id`` equals the ICAO address for now. A later tracker can split one ICAO into two
tracks (duplicate-ICAO spoofing) behind this same interface.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from adsb_trust.schema.observation import Observation

TRACKED_FIELDS = (
    "lat",
    "lon",
    "alt_baro_ft",
    "alt_geom_ft",
    "on_ground",
    "gs_kt",
    "track_deg",
    "vrate_fpm",
    "callsign",
    "squawk",
    "rssi_dbfs",
    "nic",
    "nac_p",
    "nac_v",
    "sil",
    "version",
)


@dataclass(frozen=True, slots=True)
class FieldValue:
    value: float | int | str | bool
    t: float  # event time the value was observed


@dataclass(frozen=True, slots=True)
class PositionFix:
    t: float
    lat: float
    lon: float
    alt_baro_ft: int | None


class TrackView(Protocol):
    @property
    def track_id(self) -> str: ...

    @property
    def icao(self) -> str: ...

    def latest(self, name: str) -> FieldValue | None:
        """Latest known value of a field and when it was observed, or None."""
        ...

    def positions(self) -> Sequence[PositionFix]:
        """Recent positions, oldest first (bounded history)."""
        ...


class IcaoTrackView:
    """Simple TrackView keyed by ICAO, used by tests, the mock CLI and early hosts."""

    def __init__(self, icao: str, history: int = 32) -> None:
        self._icao = icao
        self._latest: dict[str, FieldValue] = {}
        self._positions: deque[PositionFix] = deque(maxlen=history)

    @property
    def track_id(self) -> str:
        return self._icao

    @property
    def icao(self) -> str:
        return self._icao

    def latest(self, name: str) -> FieldValue | None:
        return self._latest.get(name)

    def positions(self) -> Sequence[PositionFix]:
        return tuple(self._positions)

    def ingest(self, obs: Observation) -> None:
        """Host-side update (not part of the TrackView protocol detectors see)."""
        for name in TRACKED_FIELDS:
            value = getattr(obs, name)
            if value is not None:
                self._latest[name] = FieldValue(value, obs.t)
        if obs.lat is not None and obs.lon is not None:
            self._positions.append(PositionFix(obs.t, obs.lat, obs.lon, obs.alt_baro_ft))
