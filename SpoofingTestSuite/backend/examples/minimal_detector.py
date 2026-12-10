"""The smallest useful detector: copy this file to start a new one.

It flags an aircraft whose barometric altitude is impossibly low (below -1500 ft). Real
methods (Phase 4) follow the same shape: declare what you need, keep per-track state,
return a Verdict with a trust score and reasons.
"""

from __future__ import annotations

from typing import ClassVar

from spoof_suite.plugin_api import (
    Capability,
    Detector,
    DetectorMeta,
    Observation,
    Reason,
    RunContext,
    TrackView,
    Verdict,
)


class MinimalDetector:
    meta: ClassVar[DetectorMeta] = DetectorMeta(
        name="minimal",
        version="1.0.0",
        requires=frozenset({Capability.POSITION}),
        reason_codes={"ALT_NEGATIVE": "Barometric altitude below -1500 ft"},
        params={"min_alt_ft": -1500},
    )

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._min_alt_ft = -1500

    def reset(self, ctx: RunContext) -> None:
        self._seen = set()
        self._min_alt_ft = int(ctx.params.get("min_alt_ft", -1500))

    def update(self, obs: Observation, track: TrackView) -> Verdict | None:
        if track.track_id not in self._seen:
            self._seen.add(track.track_id)
            return Verdict(
                detector=self.meta.name,
                icao=obs.icao,
                track_id=track.track_id,
                t=obs.t,
                obs_id=obs.id,
                score=None,
                status="warming",
            )
        if obs.alt_baro_ft is not None and obs.alt_baro_ft < self._min_alt_ft:
            reason = Reason(
                code="ALT_NEGATIVE",
                severity=1.0,
                message=f"Altitude {obs.alt_baro_ft} ft is below {self._min_alt_ft} ft",
                evidence={"alt_baro_ft": obs.alt_baro_ft},
            )
            return Verdict(
                detector=self.meta.name,
                icao=obs.icao,
                track_id=track.track_id,
                t=obs.t,
                obs_id=obs.id,
                score=0.0,
                status="ok",
                reasons=(reason,),
            )
        return Verdict(
            detector=self.meta.name,
            icao=obs.icao,
            track_id=track.track_id,
            t=obs.t,
            obs_id=obs.id,
            score=1.0,
            status="ok",
        )


# Type-checker proof that MinimalDetector satisfies the Detector protocol.
_check: type[Detector] = MinimalDetector
