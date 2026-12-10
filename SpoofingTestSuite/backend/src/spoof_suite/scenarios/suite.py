"""Suite configs: named sets of scenarios with a dev/test split, clean scenarios and hard
negatives, expanded deterministically from a TOML file (SCEN-09).

Split rules (enforced): a base recording belongs to one split; no attack seed or synthetic
base seed is shared between dev and test; test scenarios use different attacker RF
parameters than dev (``[test_rf]``), so thresholds tuned on dev are not graded on a copy.

Sources:
    Split by recording and seed, not by message; held-out test split; hard negatives:
    .planning/research/PITFALLS.md Pitfall 15 (overfitting) and ARCHITECTURE.md Pillar 2
    (Suite vocabulary). 02-CONTEXT.md D-49..D-51.
"""

from __future__ import annotations

import itertools
import re
import tomllib
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from spoof_suite.injector.specs import AttackSpec, parse_spec

Split = Literal["dev", "test"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Base(_Model):
    """Traffic that scenarios are built on: a recording, or a synth config plus seed."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    split: Split
    recording: str | None = None
    synth: str | None = None
    seed: int | None = None
    events: list[str] | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.recording is None) == (self.synth is None):
            raise ValueError(f"base {self.id}: give exactly one of recording or synth")
        if self.synth is not None and self.seed is None:
            raise ValueError(f"base {self.id}: synth bases need a seed")
        return self


class Group(_Model):
    kind: Literal["attack", "clean", "hard_negative"]
    bases: list[str]
    specs: list[str] = Field(default_factory=list)
    tiers: list[Literal["T0", "T1", "T2", "T3"]] | None = None
    sweep: dict[str, list[float | int | str]] = Field(default_factory=dict)
    seeds: list[int] = Field(default_factory=lambda: [0])
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _specs(self) -> Self:
        if self.kind == "attack" and not self.specs:
            raise ValueError("attack groups need specs")
        if self.kind != "attack" and self.specs:
            raise ValueError(f"{self.kind} groups have no specs")
        return self


class TestRf(_Model):
    power_offset_db: float = 0.0
    sigma_db: float = 1.5


class SuiteConfig(_Model):
    name: str
    description: str = ""
    test_rf: TestRf | None = None
    bases: list[Base]
    groups: list[Group]


class ScenarioPlan(_Model):
    name: str
    base: str
    split: Split
    kind: Literal["attack", "clean", "hard_negative"]
    seed: int
    specs: list[dict[str, Any]]
    tags: list[str]


def load_suite(path: Path) -> SuiteConfig:
    return SuiteConfig.model_validate(tomllib.loads(path.read_text("utf-8")))


def _stem(spec_path: str) -> str:
    """Spec file name without a trailing tier ("ghost-t2.toml" -> "ghost")."""
    return re.sub(r"-t[0-3]$", "", Path(spec_path).stem)


def _slug(v: object) -> str:
    return str(v).replace(".", "p").replace("-", "m")


def expand(cfg: SuiteConfig, config_dir: Path) -> list[ScenarioPlan]:
    """Every scenario the suite describes, in a stable order, after checking split rules."""
    bases = {b.id: b for b in cfg.bases}
    if len(bases) != len(cfg.bases):
        raise ValueError("duplicate base ids")
    plans: list[ScenarioPlan] = []
    for g in cfg.groups:
        for bid in g.bases:
            if bid not in bases:
                raise ValueError(f"group names unknown base {bid!r}")
            base = bases[bid]
            if g.kind == "hard_negative" and not base.events:
                raise ValueError(f"hard_negative group needs a base with events ({bid})")
            if g.kind == "clean" and base.events != []:
                raise ValueError(f"clean group needs a base with events = [] ({bid})")
            tags = sorted(set(g.tags) | {g.kind})
            if g.kind != "attack":
                for seed in g.seeds:
                    plans.append(
                        ScenarioPlan(
                            name=f"{bid}-{g.kind}-s{seed}",
                            base=bid,
                            split=base.split,
                            kind=g.kind,
                            seed=seed,
                            specs=[],
                            tags=tags,
                        )
                    )
                continue
            keys = sorted(g.sweep)
            for spec_path in g.specs:
                raw = tomllib.loads((config_dir / spec_path).read_text("utf-8"))
                for tier in g.tiers or [raw["tier"]]:
                    for values in itertools.product(*(g.sweep[k] for k in keys)) if keys else [()]:
                        data = dict(raw)
                        if tier != raw["tier"]:
                            data.pop("rf_model", None)
                        data["tier"] = tier
                        data.update(dict(zip(keys, values, strict=True)))
                        data.pop("attack_id", None)
                        spec = parse_spec(data, origin=spec_path)
                        if base.split == "test" and spec.resolved_rf().kind == "attacker_site":
                            if cfg.test_rf is None:
                                raise ValueError("suites with a test split need [test_rf]")
                            data["rf_model"] = {"kind": "attacker_site", **cfg.test_rf.model_dump()}
                            spec = parse_spec(data, origin=spec_path)
                        sweep_part = "".join(
                            f"-{k}{_slug(v)}" for k, v in zip(keys, values, strict=True)
                        )
                        for seed in g.seeds:
                            name = f"{bid}-{_stem(spec_path)}-{tier}{sweep_part}-s{seed}"
                            plans.append(
                                ScenarioPlan(
                                    name=name,
                                    base=bid,
                                    split=base.split,
                                    kind="attack",
                                    seed=seed,
                                    specs=[_spec_data(spec)],
                                    tags=sorted(set(tags) | {spec.type, tier}),
                                )
                            )
    _check(plans, cfg)
    return plans


def _spec_data(spec: AttackSpec) -> dict[str, Any]:
    return spec.model_dump(mode="json", exclude_none=True)


def _check(plans: list[ScenarioPlan], cfg: SuiteConfig) -> None:
    names = [p.name for p in plans]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ValueError(f"duplicate scenario names: {dupes[:5]}")
    seeds: dict[str, set[int]] = {"dev": set(), "test": set()}
    for p in plans:
        if p.kind == "attack":
            seeds[p.split].add(p.seed)
    shared = seeds["dev"] & seeds["test"]
    if shared:
        raise ValueError(f"attack seeds {sorted(shared)} are used in both dev and test")
    synth_keys: dict[tuple[str, int], str] = {}
    for b in cfg.bases:
        if b.synth is not None and b.seed is not None:
            other = synth_keys.get((b.synth, b.seed))
            if other is not None and other != b.split:
                raise ValueError(f"synthetic base {b.synth} seed {b.seed} is in both splits")
            synth_keys[(b.synth, b.seed)] = b.split
