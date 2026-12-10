"""Attack specs: TOML files that say which attack to inject, how strong, and from which paper.

A spec without a valid ``[cite]`` table is rejected (project rule: cite everything).
Default RF model by tier: T0 fixed, T1/T2 attacker_site, T3 distance_consistent.

Sources:
    Attack types and tiers: 02-CONTEXT.md D-37..D-40 and 02-RESEARCH.md section 2
    (S1, S2, S3, S4, S5, S9); tiers from .planning/research/PITFALLS.md Pitfall 1;
    RF models from 02-RESEARCH.md section 3 (S8, S10). TOML via stdlib tomllib.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from adsb_trust.labels.models import Cite, Tier


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RfModel(_Model):
    """How injected signal strength is made.

    fixed: one constant value. attacker_site: one ground transmitter; RSSI depends on the
    distance from the receiver to the transmitter, not to the claimed position.
    distance_consistent: RSSI matches the claimed position (a receiver-aware attacker).
    """

    kind: Literal["fixed", "attacker_site", "distance_consistent"]
    fixed_dbfs: float = Field(default=-20.0, le=0)
    site_lat: float | None = Field(default=None, ge=-90, le=90)
    site_lon: float | None = Field(default=None, ge=-180, le=180)
    site_distance_km: float = Field(default=15.0, gt=0, description="Used if no site given")
    power_offset_db: float = Field(default=0.0, description="Attacker power vs benign model")
    sigma_db: float = Field(default=1.5, ge=0)


class Target(_Model):
    """Which real aircraft to attack: a fixed ICAO, or a seeded pick among eligible ones."""

    icao: str | None = Field(default=None, pattern=r"^[0-9a-f]{6}$")
    min_positions: int = Field(default=5, ge=1)
    min_alt_ft: float | None = None


class _Common(_Model):
    attack_id: str | None = None
    tier: Tier
    onset_s: float | None = Field(default=None, ge=0, description="Seconds after recording start")
    onset_fraction: float = Field(default=0.3, ge=0, le=1)
    duration_s: float | None = Field(default=None, gt=0)
    rf_model: RfModel | None = None
    cite: Cite

    def resolved_rf(self) -> RfModel:
        if self.rf_model is not None:
            return self.rf_model
        kind = {"T0": "fixed", "T1": "attacker_site", "T2": "attacker_site"}.get(
            self.tier, "distance_consistent"
        )
        return RfModel(kind=kind)  # type: ignore[arg-type]

    @model_validator(mode="after")
    def _tier_rf(self) -> Self:
        rf = self.resolved_rf()
        if (self.tier == "T3") != (rf.kind == "distance_consistent"):
            raise ValueError("tier T3 and rf_model distance_consistent go together")
        return self


class GhostSpec(_Common):
    type: Literal["ghost"]
    count: int = Field(default=1, ge=1, le=500)


class PathShiftSpec(_Common):
    type: Literal["path_shift"]
    target: Target = Target()
    offset_km: float = Field(gt=0)
    bearing_deg: float | None = Field(default=None, ge=0, lt=360)
    rotate_deg: float = 0.0


class ReplaySpec(_Common):
    type: Literal["replay"]
    target: Target = Target(min_positions=20)
    mode: Literal["same_icao", "new_icao"] = "new_icao"
    delay_s: float = Field(gt=0)
    segment_s: float = Field(default=120.0, gt=0)
    min_segment_s: float = Field(default=60.0, gt=0)
    offset_km: float = Field(default=0.0, ge=0)
    bearing_deg: float | None = Field(default=None, ge=0, lt=360)
    verbatim_timing: bool = False


class DupIcaoSpec(_Common):
    type: Literal["dup_icao"]
    target: Target = Target(min_positions=20)
    separation_km: float = Field(gt=0)


DRIFT_UNITS = {"position": "m/s", "altitude": "ft/msg", "speed": "kt/msg", "heading": "deg/msg"}


class DriftSpec(_Common):
    type: Literal["drift"]
    target: Target = Target()
    field: Literal["position", "altitude", "speed", "heading"]
    rate: float = Field(
        gt=0, description="Units: position m/s, altitude ft/msg, speed kt/msg, heading deg/msg"
    )
    bearing_deg: float | None = Field(default=None, ge=0, lt=360)

    @property
    def unit(self) -> str:
        return DRIFT_UNITS[self.field]


AttackSpec = Annotated[
    GhostSpec | PathShiftSpec | ReplaySpec | DupIcaoSpec | DriftSpec, Field(discriminator="type")
]
_ADAPTER: TypeAdapter[AttackSpec] = TypeAdapter(AttackSpec)


def parse_spec(data: dict[str, Any], *, origin: str = "<spec>") -> AttackSpec:
    try:
        return _ADAPTER.validate_python(data)
    except ValueError as e:
        raise ValueError(f"{origin}: invalid attack spec: {e}") from e


def load_spec(path: Path) -> AttackSpec:
    return parse_spec(tomllib.loads(path.read_text("utf-8")), origin=str(path))


def spec_dict(spec: AttackSpec) -> dict[str, Any]:
    """Resolved spec (defaults filled, attack_id excluded) as plain JSON data."""
    d = spec.model_dump(mode="json", exclude={"attack_id"})
    d["rf_model"] = spec.resolved_rf().model_dump(mode="json")
    return d


def canonical_json(spec: AttackSpec) -> str:
    return json.dumps(spec_dict(spec), sort_keys=True, separators=(",", ":"))


def spec_sha256(spec: AttackSpec) -> str:
    return hashlib.sha256(canonical_json(spec).encode("utf-8")).hexdigest()


def attack_id(spec: AttackSpec) -> str:
    return spec.attack_id or f"{spec.type}-{spec_sha256(spec)[:8]}"
