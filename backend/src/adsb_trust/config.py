"""Reads configs/receiver.toml (receiver location, feed settings, SBS time zone)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from adsb_trust.schema.manifest import ReceiverInfo

DEFAULT_SBS_TZ = "America/Chicago"


@dataclass(frozen=True)
class ReceiverConfig:
    receiver: ReceiverInfo
    sbs_timezone: str


def load_receiver_config(path: Path | None) -> ReceiverConfig:
    if path is None or not path.exists():
        return ReceiverConfig(ReceiverInfo(), DEFAULT_SBS_TZ)
    data = tomllib.loads(path.read_text("utf-8"))
    rec = data.get("receiver", {})
    receiver = ReceiverInfo(
        lat=rec.get("lat"),
        lon=rec.get("lon"),
        alt_m=rec.get("alt_m"),
        provenance=rec.get("provenance", "unknown"),
    )
    tz = data.get("time", {}).get("sbs_timezone", DEFAULT_SBS_TZ)
    return ReceiverConfig(receiver, tz)
