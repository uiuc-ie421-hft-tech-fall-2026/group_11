"""JSON Schemas owned by the spoofing test suite: the verdict contract and the answer key.

The core schemas (observation, manifest) live in ``adsb_trust.schema.export`` and
``docs/schema/`` at the repository root. These live in ``SpoofingTestSuite/docs/schema/``
and are what ``spoofsuite schema export/check`` use.

Sources:
    JSON Schema draft 2020-12, https://json-schema.org/draft/2020-12/schema;
    pydantic model_json_schema, https://docs.pydantic.dev (see CREDITS.md).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from adsb_trust.schema import export as base
from spoof_suite.labels.models import LabelRow, ScenarioManifest, Truth
from spoof_suite.verdict import Verdict

BASE_ID = base.BASE_ID.replace("/docs/schema/", "/SpoofingTestSuite/docs/schema/")


def schemas() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    extra: dict[str, dict[str, Any]] = {
        "verdict.v1.json": TypeAdapter(Verdict).json_schema(),
        "labels.v1.json": TypeAdapter(LabelRow).json_schema(),
        "truth.v1.json": Truth.model_json_schema(),
        "scenario.v1.json": ScenarioManifest.model_json_schema(),
    }
    for name, schema in extra.items():
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = BASE_ID + name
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
