"""What the host gives a detector at reset: receiver, capabilities, seeded RNG, params.

Deliberately no clock and no access to labels (the answer key).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

import numpy as np

from adsb_trust.schema.capability import Capability


@dataclass(frozen=True, slots=True, kw_only=True)
class ReceiverLocation:
    lat: float
    lon: float
    alt_m: float | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunContext:
    receiver: ReceiverLocation | None
    capabilities: frozenset[Capability]
    rng: np.random.Generator
    params: Mapping[str, float | int | str | bool] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        seed: int,
        capabilities: frozenset[Capability],
        receiver: ReceiverLocation | None = None,
        params: Mapping[str, float | int | str | bool] | None = None,
    ) -> RunContext:
        return cls(
            receiver=receiver,
            capabilities=capabilities,
            rng=np.random.default_rng(seed),
            params=dict(params or {}),
        )
