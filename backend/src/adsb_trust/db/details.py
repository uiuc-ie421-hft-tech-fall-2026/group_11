"""Fields of the message types that the common recording format does not carry.

Sources:
    Downlink formats 0, 4, 5, 11, 16, 20, 21 and ADS-B type codes 28, 29: J. Sun, "The 1090
    Megahertz Riddle", 2nd ed., TU Delft OPEN Publishing, 2021, https://mode-s.org/decode/.
    Decoding: pyModeS 3.7.0 (J. Sun et al., GPL-3.0), https://github.com/junzis/pyModeS.
"""

from __future__ import annotations

from functools import lru_cache

import pyModeS

from adsb_trust.ingest.common import as_float, as_int

#: Names of the staging columns filled by ``details``, in order.
DETAIL_COLS = (
    "reply_alt_ft",
    "reply_squawk",
    "flight_status",
    "capability",
    "emergency_state",
    "selected_alt_ft",
    "selected_alt_source",
    "selected_heading_deg",
)
_NONE = (None,) * len(DETAIL_COLS)
_REPLIES = (0, 4, 5, 11, 16, 20, 21)


def details(
    raw: str | None, df: int | None, tc: int | None, crc_ok: bool | None
) -> tuple[object, ...]:
    """Values for ``DETAIL_COLS``; unknown ones are None."""
    if raw is None or not (df in _REPLIES or (crc_ok and tc in (28, 29))):
        return _NONE
    return _decode(raw)


@lru_cache(maxsize=1 << 16)  # the same reply is often sent many times in a row
def _decode(raw: str) -> tuple[object, ...]:
    d = pyModeS.decode(raw)
    source, squawk = d.get("selected_altitude_source"), d.get("squawk")
    return (
        as_int(d.get("altitude")),
        squawk if isinstance(squawk, str) else None,
        as_int(d.get("flight_status")),
        as_int(d.get("capability")),
        as_int(d.get("emergency_state")),
        as_int(d.get("selected_altitude")),
        source if isinstance(source, str) else None,
        as_float(d.get("selected_heading")),
    )
