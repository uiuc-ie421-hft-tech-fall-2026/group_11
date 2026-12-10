"""Seeded, order-independent random streams and a process-stable string hash.

Every random draw in the simulator and injector comes from here, so the same seed always
gives the same output (SCEN-01) and adding one attack does not change another's numbers.

Sources:
    NumPy docs, "Parallel random number generation" (SeedSequence, spawn keys),
    https://numpy.org/doc/stable/reference/random/parallel.html [S13].
    Python docs, object.__hash__ and PYTHONHASHSEED (str hashes are salted per process),
    https://docs.python.org/3/reference/datamodel.html#object.__hash__ [S19];
    hashlib.blake2b, https://docs.python.org/3/library/hashlib.html.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

import numpy as np


def stable_hash(text: str) -> int:
    """64-bit hash of a string that is the same in every process and on every machine."""
    return int.from_bytes(hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest(), "big")


def stream(seed: int, key: str) -> np.random.Generator:
    """A generator that depends only on (seed, key)."""
    ss = np.random.SeedSequence(entropy=seed, spawn_key=(stable_hash(key),))
    return np.random.Generator(np.random.PCG64(ss))


def streams(seed: int, keys: Iterable[str]) -> dict[str, np.random.Generator]:
    return {k: stream(seed, k) for k in keys}
