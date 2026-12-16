"""Convert a raw Beast capture (bytes as sent on port 30005) to observations.

Every frame is decoded on its own with pyModeS ``decode()``. Positions come from our own
even/odd pairing (see cpr_pairing). Time is the 48-bit MLAT counter divided by the clock
rate, relative to the first frame (12 MHz for dump1090/readsb; 1 GHz for Radarcape).

Surface positions (type codes 5-8, aircraft on the ground) get ``on_ground: true``. They only
get a lat/lon when ``surface_ref`` (a point within 45 NM, normally the receiver) is given,
because surface CPR repeats every 90 degrees.

Sources:
    Signal byte: dump1090-fa net_io.c writes round(sqrt(power) * 255),
    https://github.com/flightaware/dump1090. Message decoding: pyModeS 3.7.0 (J. Sun et al.,
    GPL-3.0), https://github.com/junzis/pyModeS. Message structure and type codes:
    J. Sun, "The 1090 Megahertz Riddle", 2nd ed., TU Delft OPEN Publishing, 2021,
    https://mode-s.org/decode/
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import pyModeS

from adsb_trust.ingest.common import as_float, as_int, finalize
from adsb_trust.ingest.cpr_pairing import CprPairer, SurfaceCprPairer
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import OBS_SCHEMA_VERSION, Kind, Observation
from adsb_trust.wire.beast import MLAT_MASK, BeastFrame, BeastReader

CAPABILITIES = {
    Capability.POSITION,
    Capability.VELOCITY,
    Capability.IDENTITY,
    Capability.RSSI,
    Capability.RSSI_PER_MESSAGE,
    Capability.INTEGRITY,
    Capability.RAW_FRAMES,
    Capability.PER_MESSAGE,
    Capability.TIMESTAMPS,
}
DEFAULT_CLOCK_HZ = 12e6


def signal_to_dbfs(signal: int) -> float | None:
    """dump1090 writes round(sqrt(power) * 255), so dBFS = 20*log10(byte/255). 0 = no level."""
    if signal <= 0:
        return None
    return round(20.0 * math.log10(signal / 255.0), 2)


def kind_for(df: int | None, tc: int | None, crc_ok: bool) -> Kind:
    if not crc_ok or df not in (17, 18) or tc is None:
        return "other"
    if 1 <= tc <= 4:
        return "ident"
    if 5 <= tc <= 18 or 20 <= tc <= 22:
        return "position"
    if tc == 19:
        return "velocity"
    if tc in (29, 31):
        return "status"
    return "other"


@dataclass(frozen=True)
class BeastResult:
    observations: list[Observation]
    skipped: dict[str, int]


class _Clock:
    """Turns the wrapping 48-bit counter into seconds since the first frame."""

    def __init__(self, hz: float) -> None:
        self.hz = hz
        self._first: int | None = None
        self._last: int | None = None
        self._wraps = 0

    def seconds(self, ticks: int) -> float:
        if self._first is None:
            self._first = ticks
        # a large backward jump means the counter wrapped
        if self._last is not None and ticks < self._last and self._last - ticks > MLAT_MASK // 2:
            self._wraps += 1
        self._last = ticks
        total = ticks + self._wraps * (MLAT_MASK + 1) - self._first
        return round(total / self.hz, 9)


class _LiveClock:
    """Wall-clock time of each frame, from the receiver's counter.

    The time a chunk arrives is late by a varying network delay, and the same for all frames in it.
    The smallest delay of the last 30 to 60 seconds says how the counter relates to the wall clock,
    and the counter then gives each frame its own time. Several antennas agree to a few
    milliseconds this way, if their computers' clocks do.
    """

    HALF_WINDOW_S = 30.0
    JUMP_S = 5.0  # more than this: the decoder or its counter restarted

    def __init__(self) -> None:
        self._best: float | None = None
        self._recent = math.inf
        self._since = 0.0

    def at(self, counter_s: float, now: float) -> float:
        offset = now - counter_s
        if self._best is None or abs(offset - self._best) > self.JUMP_S:
            self._best, self._recent, self._since = offset, offset, now
        elif now - self._since > self.HALF_WINDOW_S:
            self._best, self._recent, self._since = min(self._recent, offset), offset, now
        else:
            self._recent = min(self._recent, offset)
            self._best = min(self._best, offset)
        return round(counter_s + self._best, 6)


def _decoded_fields(d: dict[str, Any]) -> dict[str, Any]:
    vrate = d.get("vertical_rate")
    gs = d.get("groundspeed")
    track = d.get("track")
    callsign = d.get("callsign")
    return {
        "alt_baro_ft": as_int(d.get("altitude")),
        "gs_kt": as_float(gs),
        "track_deg": as_float(track),
        "vrate_fpm": as_int(vrate),
        "callsign": callsign.strip("_ ").strip() or None if isinstance(callsign, str) else None,
        "nac_p": as_int(d.get("nac_p")),
        "nac_v": as_int(d.get("nac_v")),
        "sil": as_int(d.get("sil")),
        "version": as_int(d.get("version")),
        "cpr_fmt": as_int(d.get("cpr_format")),
        "cpr_lat": as_int(d.get("cpr_lat")),
        "cpr_lon": as_int(d.get("cpr_lon")),
    }


def frames_from_bytes(chunks: Iterable[bytes]) -> tuple[list[BeastFrame], BeastReader]:
    reader = BeastReader()
    frames: list[BeastFrame] = []
    for chunk in chunks:
        frames.extend(reader.feed(chunk))
    return frames, reader


class BeastDecoder:
    """Incremental Beast frame-to-Observation decoder for batch and live TCP streams."""

    def __init__(
        self,
        *,
        clock_hz: float = DEFAULT_CLOCK_HZ,
        t0: float | None = None,
        surface_ref: tuple[float, float] | None = None,
        use_wall_clock: bool = False,
    ) -> None:
        self.reader = BeastReader()
        self.clock = _Clock(clock_hz)
        self.pairer = CprPairer()
        self.surface = SurfaceCprPairer(surface_ref) if surface_ref is not None else None
        self.t0 = t0 or 0.0
        self.use_wall_clock = use_wall_clock
        self.live = _LiveClock()
        self.skipped: dict[str, int] = {
            "heartbeats": 0,
            "mode_ac": 0,
            "status_frames": 0,
            "bad_crc": 0,
            "dropped_bytes": 0,
            "no_icao": 0,
        }

    def feed(self, chunk: bytes) -> list[Observation]:
        frames = self.reader.feed(chunk)
        self.skipped["dropped_bytes"] = self.reader.dropped_bytes
        out: list[Observation] = []
        for frame in frames:
            if frame.is_heartbeat:
                self.skipped["heartbeats"] += 1
                continue
            if frame.type == 0x31:
                self.skipped["mode_ac"] += 1
                continue
            if frame.type == 0x34:
                self.skipped["status_frames"] += 1
                continue
            if not self.use_wall_clock:
                t = self.clock.seconds(frame.mlat) + self.t0
            elif frame.mlat == 0:  # a frame without a timestamp
                t = time.time()
            else:
                t = self.live.at(self.clock.seconds(frame.mlat), time.time())
            raw = frame.payload.hex()
            d = pyModeS.decode(raw)
            icao_raw = d.get("icao")
            if not isinstance(icao_raw, str):
                self.skipped["no_icao"] += 1
                continue
            crc_ok = bool(d.get("crc_valid", False))
            if not crc_ok:
                self.skipped["bad_crc"] += 1
            df, tc = as_int(d.get("df")), as_int(d.get("typecode"))
            kind = kind_for(df, tc, crc_ok)
            fields: dict[str, Any] = {}
            if crc_ok:
                fields = _decoded_fields(d)
                if tc is not None and 5 <= tc <= 8:
                    fields["on_ground"] = True
                if (
                    kind == "position"
                    and fields["cpr_fmt"] is not None
                    and tc is not None
                    and tc < 19
                ):
                    icao = icao_raw.lower()
                    cpr = fields["cpr_fmt"], fields["cpr_lat"], fields["cpr_lon"]
                    if tc >= 9:
                        pos = self.pairer.add(icao, t, *cpr)
                    elif self.surface is not None:
                        pos = self.surface.add(icao, t, *cpr, gs_kt=fields["gs_kt"])
                    else:
                        pos = None
                    if pos is not None:
                        fields["lat"], fields["lon"] = round(pos[0], 6), round(pos[1], 6)
            out.append(
                Observation(
                    v=OBS_SCHEMA_VERSION,
                    id=0,
                    t=t,
                    src="beast",
                    icao=icao_raw.lower(),
                    kind=kind,
                    raw=raw,
                    df=df,
                    tc=tc,
                    crc_ok=crc_ok,
                    rssi_dbfs=signal_to_dbfs(frame.signal),
                    **fields,
                )
            )
        return out


def convert(
    chunks: Iterable[bytes],
    *,
    clock_hz: float = DEFAULT_CLOCK_HZ,
    t0: float | None = None,
    surface_ref: tuple[float, float] | None = None,
) -> BeastResult:
    dec = BeastDecoder(
        clock_hz=clock_hz,
        t0=t0,
        surface_ref=surface_ref,
        use_wall_clock=False,
    )
    out: list[Observation] = []
    for chunk in chunks:
        out.extend(dec.feed(chunk))
    return BeastResult(finalize(out), dec.skipped)
