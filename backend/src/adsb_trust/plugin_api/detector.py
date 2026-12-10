"""The detector contract (version 1.0.0).

A detector is a class with three things:

* ``meta``: a class attribute describing it (name, version, required capabilities,
  reason codes, default parameters).
* ``reset(ctx)``: forget all state. Called before every scenario, and on replay loop or seek.
* ``update(obs, track)``: look at one observation and return a Verdict, or None if its
  opinion did not change.

Detectors get no clock and no answer key: time comes only from ``obs.t``.
Changing anything here in a way that breaks existing detectors needs a major version bump.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import ClassVar, Protocol, runtime_checkable

from adsb_trust.plugin_api.context import RunContext
from adsb_trust.plugin_api.track import TrackView
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import Observation
from adsb_trust.schema.verdict import Verdict

API_VERSION = "1.0.0"

ParamValue = float | int | str | bool

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


@dataclass(frozen=True, slots=True, kw_only=True)
class DetectorMeta:
    """Static description of a detector.

    ``requires``: capabilities the input must have, or the host reports "na".
    ``reason_codes``: every reason code it may emit, mapped to a one-line description.
    ``default_threshold``: trust below this raises an alert (applied by the shared alert
    policy, not by the detector). ``citation``: the paper it implements (Phase 4).
    """

    name: str
    version: str
    requires: frozenset[Capability]
    reason_codes: Mapping[str, str]
    params: Mapping[str, ParamValue] = field(default_factory=dict)
    default_threshold: float = 0.5
    citation: str | None = None
    api_version: str = API_VERSION


@runtime_checkable
class Detector(Protocol):
    """What every detection algorithm implements."""

    meta: ClassVar[DetectorMeta]

    def reset(self, ctx: RunContext) -> None:
        """Forget all per-aircraft state and take the run context (seeded RNG, params...)."""
        ...

    def update(self, obs: Observation, track: TrackView) -> Verdict | None:
        """Judge the track after this observation. Return None for "no change"."""
        ...


def check_name(name: str) -> bool:
    return bool(_NAME_RE.match(name))
