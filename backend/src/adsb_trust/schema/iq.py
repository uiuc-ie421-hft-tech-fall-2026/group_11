"""The IQ manifest: a label on every IQ recording (raw radio samples) saying what it is.

An IQ recording is a folder with ``samples.<format>`` (headerless interleaved I/Q) and
``manifest.json`` (this model). Without the manifest, nobody can tell the sample format,
rate or centre frequency from the bytes alone.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IQ_MANIFEST_SCHEMA_VERSION: Literal["1.0"] = "1.0"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IqOrigin(_Model):
    """Where the samples came from."""

    kind: Literal["converted", "synthetic", "captured", "described"] = Field(
        description="converted: from another file; synthetic: made by adsbt iq synth; "
        "captured: saved from a live stream; described: an existing file given a manifest"
    )
    file: str | None = Field(default=None, description="Original file name (no directories)")
    format: str | None = Field(default=None, description="Original format or SigMF datatype")
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    note: str | None = None


class SynthInfo(_Model):
    """How a synthetic file was made; truth.jsonl next to it lists every burst."""

    seed: int
    bursts: int = Field(ge=0)
    frames: list[str] = Field(description="Hex of the distinct frames used")
    amplitude: float = Field(description="Pulse amplitude, fraction of full scale")
    noise_rms: float = Field(
        description="Noise standard deviation per I or Q, fraction of full scale"
    )
    carrier_offset_hz: float


class IqManifest(_Model):
    schema_version: Literal["1.0"] = IQ_MANIFEST_SCHEMA_VERSION
    name: str
    data_file: str
    format: Literal["sc16q11", "sc16", "uc8", "cf32"]
    sample_rate_hz: float = Field(gt=0)
    center_freq_hz: float | None = Field(default=None, description="Omitted when unknown")
    samples: int = Field(ge=0)
    duration_s: float = Field(ge=0)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    synthetic: bool = Field(description="True if the signal itself is made up")
    origin: IqOrigin
    synth: SynthInfo | None = None
    clipped_values: int | None = Field(
        default=None, description="I or Q values clipped during conversion, if converted"
    )
