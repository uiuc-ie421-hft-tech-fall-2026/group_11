"""Convert an SBS/BaseStation text capture (port 30003) to observations.

dump1090 writes local date and time with no zone, so the caller must say which zone the
receiver used. SBS has no signal strength, integrity fields or raw frames.

Sources:
    SBS field layout and local-time behaviour: dump1090-fa net_io.c (modesSendSBSOutput),
    https://github.com/flightaware/dump1090 (checked 2026-12-10).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from adsb_trust.ingest.common import as_float, as_int, finalize
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import OBS_SCHEMA_VERSION, Kind, Observation, validate
from adsb_trust.wire.sbs import SbsMessage, SbsParseError, parse_line

CAPABILITIES = {
    Capability.POSITION,
    Capability.VELOCITY,
    Capability.IDENTITY,
    Capability.PER_MESSAGE,
    Capability.TIMESTAMPS,
}

_KIND: dict[int, Kind] = {1: "ident", 2: "position", 3: "position", 4: "velocity"}


@dataclass(frozen=True)
class SbsResult:
    observations: list[Observation]
    skipped: dict[str, int]
    bad_lines: list[int]


def parse_time(date: str, time: str, tz: ZoneInfo) -> float:
    """dump1090 writes 'YYYY/MM/DD' and 'HH:MM:SS.mmm' in local time."""
    dt = datetime.strptime(f"{date} {time}", "%Y/%m/%d %H:%M:%S.%f").replace(tzinfo=tz)
    return round(dt.timestamp(), 3)


def _flag(value: str) -> bool | None:
    if value in ("-1", "1"):
        return True
    if value == "0":
        return False
    return None


def to_observation(msg: SbsMessage, tz: ZoneInfo) -> Observation:
    fields: dict[str, Any] = {
        "alt_baro_ft": as_int(msg.altitude),
        "gs_kt": as_float(msg.ground_speed),
        "track_deg": as_float(msg.track),
        "vrate_fpm": as_int(msg.vertical_rate),
        "callsign": msg.callsign or None,
        "squawk": msg.squawk or None,
        "on_ground": _flag(msg.is_on_ground),
    }
    lat, lon = as_float(msg.lat), as_float(msg.lon)
    if lat is not None and lon is not None:
        fields["lat"], fields["lon"] = lat, lon
    return Observation(
        v=OBS_SCHEMA_VERSION,
        id=0,
        t=parse_time(msg.gen_date, msg.gen_time, tz),
        src="sbs",
        icao=msg.icao.lower(),
        kind=_KIND.get(msg.msg_type, "other"),
        **fields,
    )


def convert(lines: Iterable[str], *, tz: str) -> SbsResult:
    zone = ZoneInfo(tz)
    out: list[Observation] = []
    bad: list[int] = []
    skipped = {"blank_lines": 0, "bad_lines": 0}
    for lineno, line in enumerate(lines, start=1):
        if not line.strip():
            skipped["blank_lines"] += 1
            continue
        try:
            obs = to_observation(parse_line(line), zone)
            validate(obs)
            out.append(obs)
        except (SbsParseError, ValueError):
            skipped["bad_lines"] += 1
            bad.append(lineno)
    return SbsResult(finalize(out), skipped, bad)
