"""The public API for detector authors.

Import from here (and adsb_trust.schema, spoof_suite.verdict) only.
"""

from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import Observation
from spoof_suite.plugin_api.context import ReceiverLocation, RunContext
from spoof_suite.plugin_api.detector import API_VERSION, Detector, DetectorMeta, ParamValue
from spoof_suite.plugin_api.track import FieldValue, IcaoTrackView, PositionFix, TrackView
from spoof_suite.plugin_api.validate import ContractError, validate_meta, validate_verdict
from spoof_suite.verdict import Reason, Status, Verdict

__all__ = [
    "API_VERSION",
    "Capability",
    "ContractError",
    "Detector",
    "DetectorMeta",
    "FieldValue",
    "IcaoTrackView",
    "Observation",
    "ParamValue",
    "PositionFix",
    "Reason",
    "ReceiverLocation",
    "RunContext",
    "Status",
    "TrackView",
    "Verdict",
    "validate_meta",
    "validate_verdict",
]
