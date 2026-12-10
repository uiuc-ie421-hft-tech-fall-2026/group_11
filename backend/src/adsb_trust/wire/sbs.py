"""SBS / BaseStation text format (dump1090 port 30003).

Sources:
    FlightAware dump1090-fa, net_io.c, modesSendSBSOutput (22-field MSG layout, CRLF,
    local time), https://github.com/flightaware/dump1090 (checked 2026-12-10).
"""

from __future__ import annotations

from dataclasses import dataclass

N_FIELDS = 22


@dataclass(frozen=True, slots=True)
class SbsMessage:
    msg_type: int
    icao: str
    gen_date: str
    gen_time: str
    callsign: str
    altitude: str
    ground_speed: str
    track: str
    lat: str
    lon: str
    vertical_rate: str
    squawk: str
    alert: str
    emergency: str
    spi: str
    is_on_ground: str


class SbsParseError(ValueError):
    pass


def parse_line(line: str) -> SbsMessage:
    """Parse one MSG line. Empty fields stay empty strings (meaning unknown)."""
    parts = line.rstrip("\r\n").split(",")
    if len(parts) < N_FIELDS or parts[0] != "MSG":
        raise SbsParseError(f"not a 22-field MSG line: {line[:40]!r}")
    try:
        msg_type = int(parts[1])
    except ValueError as e:
        raise SbsParseError(f"bad message type {parts[1]!r}") from e
    return SbsMessage(
        msg_type=msg_type,
        icao=parts[4].strip(),
        gen_date=parts[6].strip(),
        gen_time=parts[7].strip(),
        callsign=parts[10].strip(),
        altitude=parts[11].strip(),
        ground_speed=parts[12].strip(),
        track=parts[13].strip(),
        lat=parts[14].strip(),
        lon=parts[15].strip(),
        vertical_rate=parts[16].strip(),
        squawk=parts[17].strip(),
        alert=parts[18].strip(),
        emergency=parts[19].strip(),
        spi=parts[20].strip(),
        is_on_ground=parts[21].strip(),
    )
