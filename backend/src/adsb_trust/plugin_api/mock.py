"""A fake detector whose output exercises every part of the verdict contract.

It does not detect anything. Its verdicts depend only on (icao, observation id, seed), so
the same recording always gives the same stream. The live globe work uses this stream
before real detectors exist.
"""

from __future__ import annotations

import hashlib
from typing import ClassVar

from adsb_trust.plugin_api.context import RunContext
from adsb_trust.plugin_api.detector import DetectorMeta
from adsb_trust.plugin_api.track import TrackView
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import Observation
from adsb_trust.schema.verdict import EvidenceValue, Reason, Status, Verdict


def _unit(*parts: object) -> float:
    """Deterministic number in [0, 1) from the given parts (stable across runs and machines)."""
    digest = hashlib.sha256("|".join(map(str, parts)).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


class MockDetector:
    meta: ClassVar[DetectorMeta] = DetectorMeta(
        name="mock",
        version="1.0.0",
        requires=frozenset[Capability](),
        reason_codes={
            "MOCK_JUMP": "Pretend position jump (mock data)",
            "MOCK_RSSI": "Pretend signal strength mismatch (mock data)",
            "MOCK_DUP": "Pretend duplicate ICAO (mock data)",
        },
        params={"seed": 0, "warmup_obs": 2},
        default_threshold=0.5,
    )

    def __init__(self) -> None:
        self._seed = 0
        self._warmup = 2
        self._seen: dict[str, int] = {}

    def reset(self, ctx: RunContext) -> None:
        self._seed = int(ctx.params.get("seed", 0))
        self._warmup = int(ctx.params.get("warmup_obs", 2))
        self._seen = {}

    def update(self, obs: Observation, track: TrackView) -> Verdict | None:
        n = self._seen.get(track.track_id, 0)
        self._seen[track.track_id] = n + 1

        def verdict(
            score: float | None, status: Status, reasons: tuple[Reason, ...] = ()
        ) -> Verdict:
            return Verdict(
                detector=self.meta.name,
                icao=obs.icao,
                track_id=track.track_id,
                t=obs.t,
                obs_id=obs.id,
                score=score,
                status=status,
                reasons=reasons,
            )

        if _unit(self._seed, "na", obs.icao) < 0.08:
            return verdict(None, "na")
        if n < self._warmup:
            return verdict(None, "warming")
        if _unit(self._seed, "err", obs.icao, obs.id) < 0.01:
            return verdict(None, "error")
        aircraft_bias = _unit(self._seed, "bias", obs.icao)
        score = round(min(1.0, 0.35 + 0.65 * aircraft_bias + 0.2 * _unit(self._seed, obs.id)), 3)
        reasons: tuple[Reason, ...] = ()
        if score < 0.6:
            pick = int(_unit(self._seed, "code", obs.icao) * 3)
            options: list[tuple[str, str, dict[str, EvidenceValue]]] = [
                (
                    "MOCK_JUMP",
                    "Position jumped 12.3 km in 1.0 s (mock)",
                    {"distance_km": 12.3, "dt_s": 1.0},
                ),
                (
                    "MOCK_RSSI",
                    "Signal is 18 dB stronger than expected for 150 km (mock)",
                    {"residual_db": 18.0, "range_km": 150.0},
                ),
                ("MOCK_DUP", "Two tracks share this ICAO address (mock)", {"tracks": 2}),
            ]
            code, message, evidence = options[pick]
            reasons = (
                Reason(
                    code=code, severity=round(1.0 - score, 3), message=message, evidence=evidence
                ),
            )
        return verdict(score, "ok", reasons)
