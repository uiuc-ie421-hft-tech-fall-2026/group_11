"""Deterministic JSONL reading and writing (plain or gzip)."""

from __future__ import annotations

import gzip
import io
import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from adsb_trust.schema.observation import Observation, ObservationError, validate


def dumps_line(obj: dict[str, Any]) -> str:
    """One compact, key-sorted JSON line (same input always gives the same bytes)."""
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n"


def encode_lines(objs: Iterable[dict[str, Any]], *, gz: bool) -> bytes:
    text = "".join(dumps_line(o) for o in objs).encode("utf-8")
    if not gz:
        return text
    buf = io.BytesIO()
    # mtime=0 and an empty filename keep the gzip header identical between runs.
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as f:
        f.write(text)
    return buf.getvalue()


def _open_text(path: Path) -> io.TextIOBase:
    if path.suffix == ".gz":
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8")
    return open(path, encoding="utf-8")  # noqa: SIM115


def read_observations(path: Path) -> Iterator[Observation]:
    """Yield validated observations; errors name the line number."""
    with _open_text(path) as f:
        for lineno, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                obs = Observation.from_json_dict(json.loads(line))
                validate(obs)
            except (ValueError, TypeError, ObservationError) as e:
                raise ObservationError(f"{path}:{lineno}: {e}") from e
            yield obs


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    with _open_text(path) as f:
        for line in f:
            if line.strip():
                yield json.loads(line)
