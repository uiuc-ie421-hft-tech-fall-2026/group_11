"""Convert Hesperus test.txt (dump1090 aircraft.json records, one per line) to observations.

test.txt has no timestamps. It is 8 consecutive aircraft.json snapshots written back to back.
A record's snapshot index is how many times its ICAO appeared before. The time between
snapshots is inferred from aircraft that received no new messages: their ``seen`` age grows
by exactly the snapshot gap. Snapshot 0 is at t=0.0. A position's time is
``snapshot_t - seen_pos``; other fields are at ``snapshot_t - seen``. A position repeated in
a later snapshot with the same computed time is a stale copy and is emitted once; the same
holds for the other fields (same ``snapshot_t - seen`` means no new message arrived).
Times before the first snapshot are negative (an aircraft last heard 290 s before it).

Credit:
    test.txt and its format come from Group 10's "Hesperus" project (UIUC, Spring 2025;
    Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT license), kept in
    group_10_project-main/. See CREDITS.md.

Sources:
    aircraft.json field meanings (seen, seen_pos, rssi, nic, nac_p, ...): dump1090-fa
    README-json.md, https://github.com/flightaware/dump1090 (checked 2026-12-10).
    The snapshot-gap inference is our own method, measured on test.txt
    (.planning/phases/01-contracts-and-ingest/01-RESEARCH.md, section 1).
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from adsb_trust.ingest.common import as_float, as_int, finalize
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import OBS_SCHEMA_VERSION, Observation

CAPABILITIES = {
    Capability.POSITION,
    Capability.VELOCITY,
    Capability.IDENTITY,
    Capability.RSSI,
    Capability.INTEGRITY,
}
STALE_TOLERANCE_S = 0.15
DEFAULT_GAP_S = 1.0


class HesperusJsonError(ValueError):
    pass


@dataclass(frozen=True)
class HesperusResult:
    observations: list[Observation]
    snapshot_gaps: list[float]
    snapshots: int
    skipped: dict[str, int]


def parse_line(line: str, lineno: int) -> dict[str, Any]:
    """A line is a JSON object, or a JSON string whose content is a JSON object."""
    try:
        value = json.loads(line)
        if isinstance(value, str):
            value = json.loads(value)
    except json.JSONDecodeError as e:
        raise HesperusJsonError(f"line {lineno}: not JSON ({e})") from e
    if not isinstance(value, dict) or "hex" not in value:
        raise HesperusJsonError(f"line {lineno}: expected an aircraft record with 'hex'")
    return value


def infer_gaps(records: list[tuple[int, dict[str, Any]]], n_snapshots: int) -> list[float]:
    """Median growth of ``seen`` between snapshots for aircraft with no new messages."""
    by_hex: dict[str, dict[int, dict[str, Any]]] = defaultdict(dict)
    for snap, rec in records:
        by_hex[rec["hex"]][snap] = rec
    gaps = []
    for k in range(n_snapshots - 1):
        deltas = []
        for snaps in by_hex.values():
            a, b = snaps.get(k), snaps.get(k + 1)
            if a is None or b is None or a.get("messages") != b.get("messages"):
                continue
            sa, sb = as_float(a.get("seen")), as_float(b.get("seen"))
            if sa is not None and sb is not None and sb > sa:
                deltas.append(sb - sa)
        gaps.append(round(statistics.median(deltas), 3) if deltas else DEFAULT_GAP_S)
    return gaps


def _callsign(rec: dict[str, Any]) -> str | None:
    flight = rec.get("flight")
    if isinstance(flight, str) and flight.strip():
        return flight.strip()
    return None


def _str(rec: dict[str, Any], key: str) -> str | None:
    v = rec.get(key)
    return v if isinstance(v, str) and v else None


def _snapshot_obs(common: dict[str, Any], rec: dict[str, Any], t: float) -> Observation:
    return Observation(
        **common,
        t=t,
        kind="snapshot",
        alt_geom_ft=as_int(rec.get("alt_geom")),
        gs_kt=as_float(rec.get("gs")),
        track_deg=as_float(rec.get("track")),
        vrate_fpm=as_int(rec.get("baro_rate", rec.get("geom_rate"))),
        callsign=_callsign(rec),
        squawk=_str(rec, "squawk"),
        category=_str(rec, "category"),
        nac_v=as_int(rec.get("nac_v")),
    )


def convert(lines: Iterable[str], *, snapshot_interval: float | None = None) -> HesperusResult:
    records: list[tuple[int, dict[str, Any]]] = []
    times_seen: dict[str, int] = defaultdict(int)
    skipped = {"blank_lines": 0}
    for lineno, line in enumerate(lines, start=1):
        if not line.strip():
            skipped["blank_lines"] += 1
            continue
        rec = parse_line(line, lineno)
        rec["hex"] = str(rec["hex"]).strip().lower()
        snap = times_seen[rec["hex"]]
        times_seen[rec["hex"]] += 1
        records.append((snap, rec))
    n_snap = max((s for s, _ in records), default=-1) + 1
    if snapshot_interval is not None:
        gaps = [snapshot_interval] * max(n_snap - 1, 0)
    else:
        gaps = infer_gaps(records, n_snap)
    snap_t = [0.0]
    for g in gaps:
        snap_t.append(round(snap_t[-1] + g, 6))

    out: list[Observation] = []
    last_pos_t: dict[str, float] = {}
    last_snap_t: dict[str, float] = {}
    skipped["stale_positions"] = 0
    skipped["stale_snapshots"] = 0
    for snap, rec in records:
        icao = rec["hex"]
        t_snap = snap_t[snap]
        seen = as_float(rec.get("seen")) or 0.0
        alt = rec.get("alt_baro")
        on_ground = True if alt == "ground" else None
        alt_ft = None if alt == "ground" else as_int(alt)
        common: dict[str, Any] = {
            "v": OBS_SCHEMA_VERSION,
            "id": 0,
            "src": "ajson",
            "icao": icao,
            "rssi_dbfs": as_float(rec.get("rssi")),
            "alt_baro_ft": alt_ft,
            "on_ground": on_ground,
            "nac_p": as_int(rec.get("nac_p")),
            "sil": as_int(rec.get("sil")),
            "version": as_int(rec.get("version")),
        }
        t_msg = round(t_snap - seen, 6)
        prev_msg = last_snap_t.get(icao)
        if prev_msg is not None and abs(t_msg - prev_msg) <= STALE_TOLERANCE_S:
            skipped["stale_snapshots"] += 1
        else:
            last_snap_t[icao] = t_msg
            out.append(_snapshot_obs(common, rec, t_msg))
        lat, lon = as_float(rec.get("lat")), as_float(rec.get("lon"))
        if lat is None or lon is None:
            continue
        seen_pos = as_float(rec.get("seen_pos")) or 0.0
        t_pos = round(t_snap - seen_pos, 6)
        prev = last_pos_t.get(icao)
        if prev is not None and abs(t_pos - prev) <= STALE_TOLERANCE_S:
            skipped["stale_positions"] += 1
            continue
        last_pos_t[icao] = t_pos
        out.append(
            Observation(
                **common, t=t_pos, kind="position", lat=lat, lon=lon, nic=as_int(rec.get("nic"))
            )
        )
    return HesperusResult(finalize(out), gaps, n_snap, skipped)
