"""Checks the host applies to every DetectorMeta and Verdict."""

from __future__ import annotations

import math
import re

from adsb_trust.plugin_api.detector import API_VERSION, DetectorMeta, check_name
from adsb_trust.schema.verdict import Verdict

_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_STATUSES = ("ok", "warming", "na", "error")


class ContractError(ValueError):
    """A detector broke the plugin contract."""


def _major(version: str) -> str:
    return version.split(".", 1)[0]


def validate_meta(meta: DetectorMeta) -> None:
    if not check_name(meta.name):
        raise ContractError(f"detector name must be lower_snake, got {meta.name!r}")
    if _major(meta.api_version) != _major(API_VERSION):
        raise ContractError(
            f"{meta.name}: built for plugin API {meta.api_version}, host is {API_VERSION}"
        )
    for code in meta.reason_codes:
        if not _CODE_RE.match(code):
            raise ContractError(f"{meta.name}: reason code {code!r} must be UPPER_SNAKE")
    if not 0.0 <= meta.default_threshold <= 1.0:
        raise ContractError(f"{meta.name}: default_threshold must be in [0, 1]")


def validate_verdict(v: Verdict, meta: DetectorMeta) -> None:
    if v.detector != meta.name:
        raise ContractError(f"verdict detector {v.detector!r} != meta name {meta.name!r}")
    if v.status not in _STATUSES:
        raise ContractError(f"unknown status {v.status!r}")
    if not math.isfinite(v.t):
        raise ContractError("verdict t must be finite")
    if v.status == "ok":
        if v.score is None:
            raise ContractError("status ok needs a score")
        if not (math.isfinite(v.score) and 0.0 <= v.score <= 1.0):
            raise ContractError(f"score must be a finite number in [0, 1], got {v.score}")
    elif v.score is not None:
        raise ContractError(f"status {v.status} must not carry a score")
    for r in v.reasons:
        if r.code not in meta.reason_codes:
            raise ContractError(f"{meta.name}: reason code {r.code!r} not declared in meta")
        if not (math.isfinite(r.severity) and 0.0 <= r.severity <= 1.0):
            raise ContractError(f"reason severity must be in [0, 1], got {r.severity}")
        if not r.message:
            raise ContractError("reason message must not be empty")
        for key, value in r.evidence.items():
            if value is not None and not isinstance(value, float | int | str | bool):
                raise ContractError(f"evidence {key!r} must be a JSON scalar")
            if isinstance(value, float) and not math.isfinite(value):
                raise ContractError(f"evidence {key!r} must be finite")
