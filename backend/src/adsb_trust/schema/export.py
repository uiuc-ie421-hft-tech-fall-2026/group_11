"""Generate the published JSON Schemas from the code (single source of truth)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from adsb_trust.schema.manifest import RecordingManifest
from adsb_trust.schema.observation import Observation
from adsb_trust.schema.verdict import Verdict

BASE_ID = "https://github.com/mguerra5/group-11-adsb-spoofing/docs/schema/"


def schemas() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {
        "observation.v1.json": TypeAdapter(Observation).json_schema(),
        "verdict.v1.json": TypeAdapter(Verdict).json_schema(),
        "manifest.v1.json": RecordingManifest.model_json_schema(),
    }
    for name, schema in out.items():
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = BASE_ID + name
    return out


def render(schema: dict[str, Any]) -> str:
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def export(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, schema in schemas().items():
        path = out_dir / name
        path.write_text(render(schema), encoding="utf-8")
        written.append(path)
    return written


def drift(out_dir: Path) -> list[str]:
    """Names of committed schema files that differ from the code."""
    bad = []
    for name, schema in schemas().items():
        path = out_dir / name
        if not path.exists() or path.read_text("utf-8") != render(schema):
            bad.append(name)
    return bad
