"""Plausible ICAO addresses and callsigns drawn from a field profile.

New addresses reuse 2-hex-digit prefixes seen in the real data (for test.txt mostly the
US block, ``a0``..``ad``) and never collide with an address already in use. Callsigns
reuse the real shapes (``AAA9999`` airline, ``A99999`` N-number, ...) and the real airline
prefixes, never made-up names such as ``SPOOF01``.

Sources:
    24-bit address allocation by state: ICAO Annex 10, Vol. III, Part I, Ch. 9 [S17].
    Shapes and prefixes measured from Group 10's Hesperus test.txt [S18].
    Leak avoidance: .planning/research/PITFALLS.md Pitfall 2.
"""

from __future__ import annotations

import string
from collections.abc import Set

import numpy as np

from spoof_suite.sim.profile import FieldProfile


def new_icao(profile: FieldProfile, rng: np.random.Generator, used: Set[str]) -> str:
    for _ in range(10_000):
        prefix = profile.sample_counted(profile.icao_prefixes, rng)
        icao = prefix + "".join(f"{int(x):x}" for x in rng.integers(0, 16, size=4))
        if icao not in used:
            return icao
    raise RuntimeError("could not find an unused ICAO address")


def new_callsign(profile: FieldProfile, rng: np.random.Generator) -> str | None:
    if not profile.callsign_shapes:
        return None
    shape = profile.sample_counted(profile.callsign_shapes, rng)
    chars: list[str] = []
    prefix = ""
    if shape.startswith("AAA") and profile.callsign_prefixes:
        prefix = profile.sample_counted(profile.callsign_prefixes, rng)
    for i, c in enumerate(shape):
        if i < len(prefix):
            chars.append(prefix[i])
        elif c == "A":
            chars.append(
                "N"
                if i == 0 and shape[1:2] == "9"
                else str(rng.choice(list(string.ascii_uppercase)))
            )
        else:
            first_digit = i == 0 or shape[i - 1] != "9"
            chars.append(str(int(rng.integers(1 if first_digit else 0, 10))))
    return "".join(chars)
