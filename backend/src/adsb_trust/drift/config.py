"""drift.toml: which streams to compare, and how.

Sources: none needed (our own file format). See configs/drift.toml and docs/drift.md.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

ALIGN_METHODS = ("", "arrival_time")


class DriftConfigError(ValueError):
    """The config file is wrong; the message says where."""


@dataclass(frozen=True)
class AddedDrift:
    """Made-up drift added to a stream after reading it, to check that it is reported."""

    phase_deg_per_min: float = 0.0
    gain_db_per_min: float = 0.0
    time_ns_per_min: float = 0.0


@dataclass(frozen=True)
class StreamConfig:
    name: str
    source: Path  # an IQ source file like configs/iq-source.toml: file, tcp or pluto
    channel: int = 0  # which channel, when the source carries several
    sync_group: str = "main"  # streams that share one clock and oscillator
    offset_samples: int = 0  # skip this many samples first, to line the stream up
    test_drift: AddedDrift | None = None
    position: tuple[float, float, float] | None = None  # antenna: lat, lon (deg), height (m)


@dataclass(frozen=True)
class DriftSettings:
    method: str = "stopped_planes"
    window_s: float = 30.0
    baseline_s: float = 120.0
    min_stop_s: float = 30.0  # how long an aircraft must have stood still
    max_move_m: float = 15.0  # reported positions may scatter this much
    min_planes: int = 2  # fewer: the window is marked low confidence
    min_messages: int = 5  # per aircraft and window
    min_coherence: float = 0.6  # how alike the two signals must be, 0 to 1
    outlier_deg: float = 10.0  # an aircraft this far from the others is left out
    alert_phase_deg: float = 15.0
    alert_gain_db: float = 1.0
    alert_time_ns: float = 50.0
    # streams in other sync groups: "" = refused, "arrival_time" = lined up from shared messages
    align: str = ""
    align_search_s: float = 1.0  # how far apart the receivers' files may start
    align_max_ppm: float = 100.0  # most a sample clock can be off
    align_tolerance_us: float = 20.0
    align_min_pairs: int = 10  # shared messages needed before another box is measured
    align_span_s: float = 120.0  # only the newest pairs are fitted, to follow a slow change
    # method "solve_offsets": every stream needs a position
    ground_alt_m: float = 0.0  # height of the aircraft on the ground (the airport), metres
    offset_outlier_ns: float = 30.0  # an aircraft this far from the others in time is left out
    offset_max_spread_ns: float = 2.0  # aircraft disagreeing more than this: check the positions


@dataclass(frozen=True)
class DecoderSettings:
    binary: str = "readsb"
    # readsb stamps bit 56 (64 us after the start) and counts its 326-sample overlap: 199.8 us
    delay_us: float = 199.8


@dataclass(frozen=True)
class DriftConfig:
    reference: str
    streams: tuple[StreamConfig, ...]
    location: tuple[float, float]  # within 45 NM of the aircraft on the ground
    settings: DriftSettings = field(default_factory=DriftSettings)
    decoder: DecoderSettings = field(default_factory=DecoderSettings)

    @property
    def others(self) -> tuple[StreamConfig, ...]:
        return tuple(s for s in self.streams if s.name != self.reference)


def _build[T](cls: type[T], table: dict[str, Any], where: str) -> T:
    known = {f.name: f for f in fields(cls)}  # type: ignore[arg-type]
    if unknown := set(table) - set(known):
        raise DriftConfigError(f"{where}: unknown setting(s) {', '.join(sorted(unknown))}")
    values: dict[str, Any] = {}
    for k, v in table.items():
        want = known[k].type
        numeric = isinstance(v, int | float) and not isinstance(v, bool)
        if want == "float" and numeric:
            values[k] = float(v)
        elif (want == "int" and numeric and isinstance(v, int)) or (
            want == "str" and isinstance(v, str)
        ):
            values[k] = v
        else:
            raise DriftConfigError(f"{where}: {k} must be a {want}")
    return cls(**values)


def _stream(table: dict[str, Any], folder: Path) -> StreamConfig:
    t = dict(table)
    name = t.get("name", "?")
    test = t.pop("test_drift", None)
    position = _position(t.pop("position", None), name)
    try:
        source = folder / t.pop("source")
    except KeyError as e:
        raise DriftConfigError(f"stream {name}: source is missing") from e
    made = _build(_StreamTable, t, f"stream {name}")
    if not made.name:
        raise DriftConfigError("every stream needs a name")
    if made.offset_samples < 0 or made.channel < 0:
        raise DriftConfigError(f"stream {name}: channel and offset_samples must not be negative")
    drift = None if test is None else _build(AddedDrift, test, f"stream {name} test_drift")
    return StreamConfig(
        made.name, source, made.channel, made.sync_group, made.offset_samples, drift, position
    )


def _position(value: Any, name: str) -> tuple[float, float, float] | None:
    if value is None:
        return None
    numbers = isinstance(value, list) and all(
        isinstance(v, int | float) and not isinstance(v, bool) for v in value
    )
    if not numbers or len(value) != 3:
        raise DriftConfigError(f"stream {name}: position must be [lat, lon, height_m]")
    lat, lon, alt = (float(v) for v in value)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise DriftConfigError(f"stream {name}: position latitude or longitude out of range")
    return lat, lon, alt


@dataclass(frozen=True)
class _StreamTable:
    name: str = ""
    channel: int = 0
    sync_group: str = "main"
    offset_samples: int = 0


def load_config(path: Path) -> DriftConfig:
    data = tomllib.loads(path.read_text("utf-8"))
    streams = tuple(_stream(s, path.parent) for s in data.get("stream", []))
    names = [s.name for s in streams]
    if len(names) < 2 or len(set(names)) != len(names):
        raise DriftConfigError("need at least two [[stream]] blocks with different names")
    reference = data.get("reference")
    if reference not in names:
        raise DriftConfigError(f"reference {reference!r} is not one of the streams")
    loc = data.get("location", {})
    if not {"lat", "lon"} <= set(loc):
        raise DriftConfigError("[location] needs lat and lon (within 45 NM of the airport)")
    settings = _build(DriftSettings, data.get("drift", {}), "[drift]")
    if settings.window_s <= 0 or settings.min_planes < 1 or settings.min_messages < 1:
        raise DriftConfigError("[drift]: window_s, min_planes and min_messages must be positive")
    if settings.method == "solve_offsets" and any(s.position is None for s in streams):
        missing = ", ".join(s.name for s in streams if s.position is None)
        raise DriftConfigError(
            f'method "solve_offsets" needs a position for every stream: {missing}'
        )
    if settings.align not in ALIGN_METHODS:
        raise DriftConfigError(
            f"[drift]: align must be one of {', '.join(repr(a) for a in ALIGN_METHODS)}"
        )
    group = {s.name: s.sync_group for s in streams}
    for s in streams:
        if s.sync_group != group[reference] and not settings.align:
            raise DriftConfigError(
                f"stream {s.name} is in another sync_group than {reference}: receivers that do "
                'not share a clock cannot be compared unless [drift] align = "arrival_time"'
            )
    return DriftConfig(
        reference,
        streams,
        (float(loc["lat"]), float(loc["lon"])),
        settings,
        _build(DecoderSettings, data.get("decoder", {}), "[decoder]"),
    )
