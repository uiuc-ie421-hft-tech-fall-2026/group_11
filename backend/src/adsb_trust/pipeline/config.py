"""Read configs/pipeline.toml: which IQ source, whether to save raw IQ, which decoder(s)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

DecoderKind = Literal["readsb", "dump1090-fa"]


@dataclass(frozen=True)
class DecoderConfig:
    kind: DecoderKind = "readsb"
    binary: str = "readsb"
    beast_port: int | None = None  # internal Beast port when several decoders are merged


@dataclass(frozen=True)
class OutputConfig:
    """What the pipeline serves to the globe and the database (one set, even when merged)."""

    host: str = "127.0.0.1"
    beast_port: int = 30005
    sbs_port: int = 30003
    raw_port: int = 30002
    json_dir: Path | None = None
    json_every_s: float = 1.0
    db_file: Path | None = None  # readsb aircraft database (registration and type)
    verbatim: bool = False
    merger_binary: str = "readsb"
    # receiver location: decoders need it to place aircraft on the ground (surface positions)
    lat: float | None = None
    lon: float | None = None


@dataclass(frozen=True)
class SplitConfig:
    enabled: bool = False
    dir: Path = Path("data/iq/captures")
    buffer: str = "512M"  # mbuffer -m: memory that absorbs disk stalls (9.6 MB/s at 2.4 MS/s)
    binary: str = "mbuffer"


@dataclass(frozen=True)
class PipelineConfig:
    source: Path
    decoders: tuple[DecoderConfig, ...] = (DecoderConfig(),)
    output: OutputConfig = field(default_factory=OutputConfig)
    split: SplitConfig = field(default_factory=SplitConfig)


def _path(base: Path, value: str | None) -> Path | None:
    if value is None:
        return None
    p = Path(value)
    return p if p.is_absolute() else Path(os.path.normpath(base / p))


def load_pipeline(path: Path) -> PipelineConfig:
    """Parse the TOML (relative paths are relative to the file)."""
    base = path.parent
    data = tomllib.loads(path.read_text("utf-8"))
    src = _path(base, data.get("iq", {}).get("source"))
    if src is None:
        raise ValueError(f"{path}: [iq] source is required")
    decoders = []
    for d in data.get("decoder", [{}]):
        kind = d.get("kind", "readsb")
        if kind not in ("readsb", "dump1090-fa"):
            raise ValueError(f"{path}: unknown decoder kind {kind!r}")
        decoders.append(
            DecoderConfig(
                kind=kind,
                binary=str(d.get("binary", "readsb" if kind == "readsb" else "dump1090-fa")),
                beast_port=int(d["beast_port"]) if "beast_port" in d else None,
            )
        )
    if not decoders:
        raise ValueError(f"{path}: at least one [[decoder]] is required")
    o = data.get("output", {})
    loc = data.get("location", {})
    if ("lat" in loc) != ("lon" in loc):
        raise ValueError(f"{path}: [location] needs both lat and lon")
    out = OutputConfig(
        host=str(o.get("host", "127.0.0.1")),
        beast_port=int(o.get("beast_port", 30005)),
        sbs_port=int(o.get("sbs_port", 30003)),
        raw_port=int(o.get("raw_port", 30002)),
        json_dir=_path(base, o.get("json_dir")),
        json_every_s=float(o.get("json_every_s", 1.0)),
        db_file=_path(base, o.get("db_file")),
        verbatim=bool(o.get("verbatim", False)),
        merger_binary=str(o.get("merger_binary", "readsb")),
        lat=float(loc["lat"]) if "lat" in loc else None,
        lon=float(loc["lon"]) if "lon" in loc else None,
    )
    s = data.get("split", {})
    split = SplitConfig(
        enabled=bool(s.get("enabled", False)),
        dir=_path(base, s.get("dir")) or base / "data/iq/captures",
        buffer=str(s.get("buffer", "512M")),
        binary=str(s.get("binary", "mbuffer")),
    )
    return PipelineConfig(src, tuple(decoders), out, split)
