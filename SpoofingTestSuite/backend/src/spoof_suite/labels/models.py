"""Answer-key and scenario manifest models (pydantic, validated at file boundaries).

A scenario folder holds obs.jsonl + manifest.json (what detectors get), scenario.json
(how it was made) and truth/ (labels.jsonl per message, truth.json per attack). See
docs/answer-key.md.

Sources:
    .planning/phases/02-spoof-injection-and-answer-key/02-CONTEXT.md, D-42..D-46;
    .planning/research/ARCHITECTURE.md, Pillar 2; PITFALLS.md Pitfalls 1, 2, 7;
    attacker tiers follow PITFALLS.md Pitfall 1.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from spoof_suite.sources import check_keys

AttackType = Literal["ghost", "path_shift", "replay", "dup_icao", "drift"]
Tier = Literal["T0", "T1", "T2", "T3"]
Scalar = str | int | float | bool | None
TRUTH_SCHEMA_VERSION: Literal["1.0"] = "1.0"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Cite(_Model):
    """Where an attack comes from: source keys from sources.toml plus an optional note."""

    sources: list[str]
    note: str = ""

    @field_validator("sources")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        check_keys(v)
        return v


class LabelRow(_Model):
    """One injected or modified message. Ids not listed in labels.jsonl are legit."""

    id: int = Field(ge=0, description="Observation id in this scenario's obs.jsonl")
    attack_id: str
    action: Literal["injected", "modified"]
    changed: list[str] | None = Field(default=None, description="Fields changed (modified)")
    orig: dict[str, Scalar] | None = Field(default=None, description="Original values")
    src_id: int | None = Field(default=None, description="Id in the source recording")
    stream: Literal["spoof"] | None = Field(
        default=None, description="Set on duplicate-ICAO clone messages"
    )
    offset: float | None = Field(
        default=None, description="Size of the change at this message, in the attack's unit"
    )

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.action == "modified":
            if not self.changed or self.orig is None or self.src_id is None:
                raise ValueError("modified rows need changed, orig and src_id")
            if set(self.orig) != set(self.changed):
                raise ValueError("orig must have exactly the changed fields")
        elif self.src_id is not None or self.changed or self.orig:
            raise ValueError("injected rows have no src_id, changed or orig")
        return self


class Magnitude(_Model):
    name: str
    value: float
    unit: str


class AttackTruth(_Model):
    """One attack: when, what, how strong, and where it comes from."""

    attack_id: str
    type: AttackType
    tier: Tier
    icao: str = Field(description="ICAO the spoofed messages carry")
    target_icao: str | None = Field(default=None, description="Real aircraft attacked, if any")
    t_onset: float
    t_end: float
    magnitude: Magnitude
    rf_model: str
    params: dict[str, Any]
    cite: Cite
    n_messages: int = Field(ge=0)
    passes_speed_gate: bool | None = Field(
        default=None, description="Would dump1090's position speed check let it through?"
    )

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.t_onset > self.t_end:
            raise ValueError("t_onset must be <= t_end")
        return self


class BenignEvent(_Model):
    """A normal thing that may fool detectors (hard negative). Never labeled as spoof."""

    type: str
    icao: str
    t_start: float
    t_end: float
    params: dict[str, Any] = Field(default_factory=dict)
    removed: int = Field(default=0, ge=0, description="Messages removed (dropouts)")


class Truth(_Model):
    schema_version: Literal["1.0"] = TRUTH_SCHEMA_VERSION
    scenario: str
    attacks: list[AttackTruth]
    benign_events: list[BenignEvent]
    exposure: dict[str, float] = Field(
        description="Legit aircraft-seconds per ICAO (gaps over 60 s not counted)"
    )

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [a.attack_id for a in self.attacks]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate attack_id in truth")
        return self


def check_consistency(truth: Truth, labels: list[LabelRow]) -> None:
    """Labels must be sorted, unique, and refer to attacks in truth; counts must match."""
    known = {a.attack_id: a for a in truth.attacks}
    prev = -1
    counts: dict[str, int] = {}
    for row in labels:
        if row.id <= prev:
            raise ValueError(f"label ids must be strictly increasing (id {row.id})")
        prev = row.id
        if row.attack_id not in known:
            raise ValueError(f"label id {row.id} names unknown attack {row.attack_id}")
        counts[row.attack_id] = counts.get(row.attack_id, 0) + 1
    for a in truth.attacks:
        if counts.get(a.attack_id, 0) != a.n_messages:
            raise ValueError(f"attack {a.attack_id}: n_messages does not match labels")


class SourceRef(_Model):
    recording: str
    obs_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    credit: str | None = None


class SpecRef(_Model):
    attack_id: str
    type: AttackType
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    spec: dict[str, Any]


class ScenarioManifest(_Model):
    """scenario.json: everything needed to rebuild the scenario. No wall-clock values."""

    schema_version: Literal["1.0"] = "1.0"
    name: str
    source: SourceRef
    specs: list[SpecRef]
    seed: int
    injector_version: str
    versions: dict[str, str]
    layer: Literal["post_receiver"] = "post_receiver"
    split: Literal["dev", "test", "none"] = "none"
    kind: Literal["attack", "clean", "hard_negative"]
    tags: list[str] = Field(default_factory=list)
    outputs: dict[str, str]
    counts: dict[str, int]
