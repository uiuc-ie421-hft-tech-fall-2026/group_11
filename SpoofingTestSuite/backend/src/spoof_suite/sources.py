"""The project's citation registry (``sources.toml``), so code can require valid citations.

Sources:
    Project rule "cite everything" (.planning/CONVENTIONS.md); the source list itself is
    in sources.toml and .planning/phases/02-spoof-injection-and-answer-key/02-RESEARCH.md.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import cache
from importlib import resources


@dataclass(frozen=True)
class Source:
    key: str
    ref: str
    url: str
    status: str
    used_for: str


@cache
def registry() -> dict[str, Source]:
    text = resources.files("spoof_suite").joinpath("sources.toml").read_text("utf-8")
    data = tomllib.loads(text)
    return {k: Source(key=k, **v) for k, v in data.items()}


def check_keys(keys: tuple[str, ...] | list[str]) -> None:
    """Raise ValueError if keys is empty or names a source that is not in the registry."""
    if not keys:
        raise ValueError("at least one source key is required (cite everything)")
    unknown = [k for k in keys if k not in registry()]
    if unknown:
        raise ValueError(f"unknown source key(s) {unknown}; add them to sources.toml first")
