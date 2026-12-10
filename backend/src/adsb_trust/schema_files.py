"""All published JSON Schemas (Phase 1 contracts plus the Phase 2 answer key).

The schema package must not import the answer key (labels are kept away from plugin
code), so the combined list lives here and is what ``adsbt schema export/check`` use.

Sources:
    JSON Schema draft 2020-12, https://json-schema.org/draft/2020-12/schema;
    pydantic model_json_schema, https://docs.pydantic.dev (see CREDITS.md).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from adsb_trust.labels.models import LabelRow, ScenarioManifest, Truth
from adsb_trust.schema import export as base


def schemas() -> dict[str, dict[str, Any]]:
    out = base.schemas()
    extra: dict[str, dict[str, Any]] = {
        "labels.v1.json": TypeAdapter(LabelRow).json_schema(),
        "truth.v1.json": Truth.model_json_schema(),
        "scenario.v1.json": ScenarioManifest.model_json_schema(),
    }
    for name, schema in extra.items():
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = base.BASE_ID + name
    out.update(extra)
    return out


def export(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, schema in schemas().items():
        path = out_dir / name
        path.write_text(base.render(schema), encoding="utf-8")
        written.append(path)
    return written


def drift(out_dir: Path) -> list[str]:
    bad = []
    for name, schema in schemas().items():
        path = out_dir / name
        if not path.exists() or path.read_text("utf-8") != base.render(schema):
            bad.append(name)
    return bad
