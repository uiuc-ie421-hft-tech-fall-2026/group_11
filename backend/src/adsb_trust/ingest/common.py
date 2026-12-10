"""Helpers shared by converters.

Sources: none needed (internal helpers).
"""

from __future__ import annotations

from collections.abc import Iterable

from adsb_trust.schema.observation import Observation


def finalize(observations: Iterable[Observation]) -> list[Observation]:
    """Sort by (t, icao, kind, original order) and assign ids 0..n-1."""
    indexed = list(enumerate(observations))
    indexed.sort(key=lambda p: (p[1].t, p[1].icao, p[1].kind, p[0]))
    out = []
    for new_id, (_, obs) in enumerate(indexed):
        out.append(_with_id(obs, new_id))
    return out


def _with_id(obs: Observation, new_id: int) -> Observation:
    data = obs.to_json_dict()
    data["id"] = new_id
    return Observation.from_json_dict(data)


def as_float(value: object) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def as_int(value: object) -> int | None:
    f = as_float(value)
    return None if f is None else int(round(f))
