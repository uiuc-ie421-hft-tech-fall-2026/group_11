"""Shared data types: observations, capabilities, manifests, verdicts."""

from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import (
    OBS_SCHEMA_VERSION,
    Kind,
    Observation,
    ObservationError,
    Src,
    validate,
)
from adsb_trust.schema.verdict import Reason, Status, Verdict

__all__ = [
    "OBS_SCHEMA_VERSION",
    "Capability",
    "Kind",
    "Observation",
    "ObservationError",
    "Reason",
    "Src",
    "Status",
    "Verdict",
    "validate",
]
