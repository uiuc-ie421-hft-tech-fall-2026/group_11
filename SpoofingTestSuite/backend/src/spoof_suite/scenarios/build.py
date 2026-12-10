"""``adsbt suite build``: materialize every scenario of a suite plus a ``suite.json`` index.

Scenarios already built with the same inputs are kept (cache by input hash). Attacks a
base cannot express (for example duplicate ICAO on aircraft.json data) are skipped and
listed with the reason, never silently dropped.

Sources:
    02-CONTEXT.md D-49..D-51; .planning/research/ARCHITECTURE.md Pillar 2 ("Materializes
    scenarios on demand from (source hash, spec, seed)").
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from adsb_trust import __version__
from adsb_trust.recording.writer import MANIFEST_FILE
from spoof_suite.injector.engine import InjectionError, inject, read_scenario
from spoof_suite.injector.specs import parse_spec
from spoof_suite.scenarios.suite import ScenarioPlan, expand, load_suite
from spoof_suite.sim.profile import FieldProfile, measure
from spoof_suite.sim.synth import write_synth

SUITE_FILE = "suite.json"
BASES_DIR = "_bases"


@dataclass
class BuildResult:
    built: int
    cached: int
    skipped: int
    index: dict[str, Any]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dump(obj: object) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def build_suite(config_path: Path, out: Path, *, log: Any = None) -> BuildResult:
    cfg = load_suite(config_path)
    cdir = config_path.parent
    plans = expand(cfg, cdir)
    out.mkdir(parents=True, exist_ok=True)
    old: dict[str, str] = {}
    if (out / SUITE_FILE).exists():
        prev = json.loads((out / SUITE_FILE).read_text("utf-8"))
        old = {s["name"]: s["input_sha256"] for s in prev.get("scenarios", [])}

    base_dirs: dict[str, Path] = {}
    base_info = []
    for b in cfg.bases:
        if b.recording is not None:
            d = (cdir / b.recording).resolve()
        else:
            assert b.synth is not None and b.seed is not None
            d = out / BASES_DIR / b.id
            synth_path = (cdir / b.synth).resolve()
            key = _sha(synth_path.read_bytes() + f"|{b.seed}|{b.events}|{__version__}".encode())
            marker = d / ".input_sha256"
            if not (marker.exists() and marker.read_text() == key):
                write_synth(synth_path, b.seed, d, events=b.events, name=b.id)
                marker.write_text(key)
        base_dirs[b.id] = d
        base_info.append(
            {
                "id": b.id,
                "split": b.split,
                "manifest_sha256": _sha((d / MANIFEST_FILE).read_bytes()),
                "kind": "recording" if b.recording else "synth",
            }
        )

    profiles: dict[str, FieldProfile] = {}
    scenarios, skipped = [], []
    built = cached = 0
    for p in plans:
        base_sha = next(x["manifest_sha256"] for x in base_info if x["id"] == p.base)
        key = _sha(
            json.dumps(
                {"base": base_sha, "plan": p.model_dump(mode="json"), "v": __version__},
                sort_keys=True,
            ).encode()
        )
        sdir = out / p.name
        if old.get(p.name) == key and (sdir / "scenario.json").exists():
            cached += 1
        else:
            if p.base not in profiles:
                profiles[p.base] = measure(base_dirs[p.base])
            try:
                inject(
                    base_dirs[p.base],
                    [parse_spec(s) for s in p.specs],
                    p.seed,
                    sdir,
                    name=p.name,
                    profile=profiles[p.base],
                    split=p.split,
                    tags=p.tags,
                )
            except InjectionError as e:
                skipped.append({"name": p.name, "reason": str(e)})
                continue
            built += 1
            if log:
                log(f"built {p.name}")
        sm = read_scenario(sdir)
        scenarios.append(
            {
                "name": p.name,
                "base": p.base,
                "split": p.split,
                "kind": sm.kind,
                "tags": p.tags,
                "input_sha256": key,
                "scenario_sha256": _sha((sdir / "scenario.json").read_bytes()),
                "counts": sm.counts,
            }
        )
    index = {
        "schema_version": "1.0",
        "name": cfg.name,
        "description": cfg.description,
        "config_sha256": _sha(config_path.read_bytes()),
        "bases": base_info,
        "scenarios": scenarios,
        "skipped": skipped,
    }
    (out / SUITE_FILE).write_text(_dump(index), encoding="utf-8")
    return BuildResult(built, cached, len(skipped), index)


def scenario_dirs(suite_dir: Path) -> list[tuple[dict[str, Any], Path]]:
    index = json.loads((suite_dir / SUITE_FILE).read_text("utf-8"))
    return [(s, suite_dir / s["name"]) for s in index["scenarios"]]


__all__ = ["build_suite", "scenario_dirs", "ScenarioPlan"]
