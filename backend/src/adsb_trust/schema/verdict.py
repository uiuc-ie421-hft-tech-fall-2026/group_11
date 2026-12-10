"""What a detector answers about one aircraft after one observation.

``score`` is TRUST: 1.0 means fully trusted, 0.0 means certainly spoofed. It is present
only when ``status`` is "ok". "warming" (not enough data yet), "na" (the data lacks
something the detector needs) and "error" (the detector failed) never count as a pass.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

Status = Literal["ok", "warming", "na", "error"]
EvidenceValue = float | int | str | bool | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Reason:
    """Why a detector lowered (or kept) its trust score.

    ``code`` is an UPPER_SNAKE name the detector declared in its meta, ``severity`` is 0..1,
    ``message`` is one sentence a person can read, ``evidence`` holds the numbers behind it
    (units in the key names, e.g. ``distance_km``).
    """

    code: str
    severity: float
    message: str
    evidence: Mapping[str, EvidenceValue] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class Verdict:
    """One detector's opinion of one track at one event time."""

    detector: str
    icao: str
    track_id: str
    t: float
    obs_id: int | None
    score: float | None
    status: Status
    reasons: tuple[Reason, ...] = ()
