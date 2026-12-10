"""Capabilities: what a data source can provide, and what a detector needs.

The same names are used in recording manifests and in DetectorMeta.requires, so the
plugin host can say "not applicable" when a detector needs something the data lacks.
"""

from enum import StrEnum


class Capability(StrEnum):
    POSITION = "position"  # decoded latitude/longitude
    VELOCITY = "velocity"  # ground speed, track, vertical rate
    IDENTITY = "identity"  # callsign, squawk, category
    RSSI = "rssi"  # any signal strength (aircraft.json gives an 8-message average)
    RSSI_PER_MESSAGE = "rssi_per_message"  # signal strength of each message (Beast only)
    INTEGRITY = "integrity"  # NIC / NACp / SIL integrity and accuracy fields
    RAW_FRAMES = "raw_frames"  # the raw Mode S message bits (needed for CPR checks)
    PER_MESSAGE = "per_message"  # every message is visible, so duplicate ICAOs can show
    TIMESTAMPS = "timestamps"  # measured message times (not inferred or made up)
