"""The canonical observation: one ADS-B message (or one aircraft.json record), in one shape.

Every converter (aircraft.json, SBS, Beast) produces these, every detector receives these,
and one observation is one line of ``obs.jsonl``. Unknown values are ``None`` in Python and
left out of the JSON line; they are never filled with zero.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, fields
from typing import Any, Literal

OBS_SCHEMA_VERSION = 1

# "sim": made by our own traffic simulator (Phase 2). Injected spoof messages keep the
# src of the recording they are injected into, so src never reveals a label.
Src = Literal["ajson", "sbs", "beast", "sim"]
Kind = Literal["position", "velocity", "ident", "status", "snapshot", "other"]

_ICAO_RE = re.compile(r"^~?[0-9a-f]{6}$")


class ObservationError(ValueError):
    """An observation breaks a schema rule."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Observation:
    """One message from one aircraft.

    Required: ``v`` schema version, ``id`` position in the recording, ``t`` event time in
    seconds (when the data was true), ``src`` source format, ``icao`` 24-bit address as six
    lowercase hex characters (a leading ``~`` marks a non-ICAO TIS-B address), ``kind``
    which message type produced it. Units are in the field names.
    """

    v: int
    id: int
    t: float
    src: Src
    icao: str
    kind: Kind
    t_recv: float | None = None
    lat: float | None = None
    lon: float | None = None
    alt_baro_ft: int | None = None
    alt_geom_ft: int | None = None
    on_ground: bool | None = None
    gs_kt: float | None = None
    track_deg: float | None = None
    vrate_fpm: int | None = None
    callsign: str | None = None
    squawk: str | None = None
    category: str | None = None
    rssi_dbfs: float | None = None
    nic: int | None = None
    nac_p: int | None = None
    nac_v: int | None = None
    sil: int | None = None
    version: int | None = None
    raw: str | None = None
    df: int | None = None
    tc: int | None = None
    crc_ok: bool | None = None
    cpr_fmt: int | None = None
    cpr_lat: int | None = None
    cpr_lon: int | None = None

    def to_json_dict(self) -> dict[str, Any]:
        """Dict for one JSONL line, with unknown (None) fields left out."""
        out: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if value is not None:
                out[f.name] = value
        return out

    @classmethod
    def from_json_dict(cls, data: dict[str, Any]) -> Observation:
        known = OBSERVATION_FIELDS
        unknown = set(data) - known
        if unknown:
            raise ObservationError(f"unknown field(s): {sorted(unknown)}")
        return cls(**data)


OBSERVATION_FIELDS = frozenset(f.name for f in fields(Observation))


def _range(name: str, value: float | int | None, lo: float, hi: float) -> None:
    if value is None:
        return
    if isinstance(value, float) and not math.isfinite(value):
        raise ObservationError(f"{name} must be finite, got {value}")
    if not lo <= value <= hi:
        raise ObservationError(f"{name} must be in [{lo}, {hi}], got {value}")


def validate(obs: Observation) -> None:
    """Check schema rules. Called by readers, writers and tests, not on the hot path."""
    if obs.v != OBS_SCHEMA_VERSION:
        raise ObservationError(f"unsupported observation schema version {obs.v}")
    if obs.id < 0:
        raise ObservationError("id must be >= 0")
    if not math.isfinite(obs.t):
        raise ObservationError("t must be finite")
    if obs.t_recv is not None and not math.isfinite(obs.t_recv):
        raise ObservationError("t_recv must be finite")
    if not _ICAO_RE.match(obs.icao):
        raise ObservationError(f"icao must be 6 lowercase hex chars, got {obs.icao!r}")
    if (obs.lat is None) != (obs.lon is None):
        raise ObservationError("lat and lon must both be present or both absent")
    _range("lat", obs.lat, -90.0, 90.0)
    _range("lon", obs.lon, -180.0, 180.0)
    _range("rssi_dbfs", obs.rssi_dbfs, -200.0, 0.0)
    _range("gs_kt", obs.gs_kt, 0.0, 5000.0)
    _range("track_deg", obs.track_deg, 0.0, 360.0)
    _range("nic", obs.nic, 0, 11)
    _range("nac_p", obs.nac_p, 0, 11)
    _range("nac_v", obs.nac_v, 0, 4)
    _range("sil", obs.sil, 0, 3)
    _range("version", obs.version, 0, 7)
    _range("cpr_fmt", obs.cpr_fmt, 0, 1)
    if obs.raw is not None and not re.fullmatch(r"[0-9a-f]+", obs.raw):
        raise ObservationError("raw must be lowercase hex")
