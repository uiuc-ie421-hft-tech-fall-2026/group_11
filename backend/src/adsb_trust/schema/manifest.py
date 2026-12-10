"""The recording manifest: a label on every recording saying what it is and what it can support."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from adsb_trust.schema.capability import Capability

MANIFEST_SCHEMA_VERSION: Literal["1.0"] = "1.0"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceInfo(_Model):
    """The original file the recording was converted from."""

    format: Literal["hesperus-json", "sbs", "beast", "sim"]
    file: str = Field(description="Original file name (no directories)")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)


class OutputInfo(_Model):
    file: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ConverterInfo(_Model):
    name: str
    version: str = Field(description="adsb-trust package version")
    pymodes_version: str | None = None
    options: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class ReceiverInfo(_Model):
    """Where the antenna is. Unknown until the professor confirms it."""

    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    alt_m: float | None = None
    provenance: Literal["configured", "estimated", "unknown"] = "unknown"

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.provenance == "unknown":
            if self.lat is not None or self.lon is not None or self.alt_m is not None:
                raise ValueError("receiver location must be empty when provenance is unknown")
        elif self.lat is None or self.lon is None:
            raise ValueError("receiver lat and lon are required unless provenance is unknown")
        return self


class TimeInfo(_Model):
    """How the event times in the recording were obtained.

    absolute: real clock times (epoch seconds). relative: measured, but only relative to the
    first message. inferred: estimated from indirect clues. synthetic: made up.
    synthetic_time is true for inferred and synthetic, and must agree with kind.
    """

    kind: Literal["absolute", "relative", "inferred", "synthetic"]
    synthetic_time: bool
    method: str
    origin: float | None = Field(default=None, description="Epoch seconds of t=0, if known")

    @model_validator(mode="after")
    def _check(self) -> Self:
        expected = self.kind in ("inferred", "synthetic")
        if self.synthetic_time != expected:
            raise ValueError(f"synthetic_time must be {expected} when time kind is {self.kind}")
        return self


class Counts(_Model):
    observations: int = Field(ge=0)
    aircraft: int = Field(ge=0)
    positions: int = Field(ge=0)
    by_kind: dict[str, int]
    by_src: dict[str, int]
    t_backwards: int = Field(ge=0, description="Times t went backwards between lines")
    skipped: dict[str, int] = Field(
        default_factory=dict, description="Input items skipped by the converter, by reason"
    )


class RecordingManifest(_Model):
    """Written as manifest.json next to obs.jsonl. Contains no wall-clock values."""

    schema_version: Literal["1.0"] = MANIFEST_SCHEMA_VERSION
    name: str
    source: SourceInfo
    output: OutputInfo
    converter: ConverterInfo
    receiver: ReceiverInfo
    synthetic: bool = Field(description="True if the traffic itself is made up")
    time: TimeInfo
    capabilities: list[Capability]
    counts: Counts
    t_min: float | None
    t_max: float | None
