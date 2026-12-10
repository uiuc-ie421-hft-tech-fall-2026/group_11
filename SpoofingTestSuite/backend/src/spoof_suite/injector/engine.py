"""The injector: recording + attack specs + seed -> scenario folder with an answer key.

Steps: read the recording, measure (or load) its field profile, run each attack on the
original recording with its own random stream, merge injected messages in by event time
(seeded tie-break, legit order kept), give every message a new id, and write
obs.jsonl + manifest.json (what detectors get), scenario.json (how it was made) and
truth/ (labels). Same inputs always give the same bytes (SCEN-01).

Sources:
    .planning/research/ARCHITECTURE.md, Pillar 2 ("Injection is offline"; same input +
    spec + seed = byte-identical output); 02-CONTEXT.md D-42..D-47; independent seeded
    streams: NumPy SeedSequence [S13]; process-stable tie-break hash [S19]; receiver
    speed check: dump1090-fa track.c [S11]; leakage concerns: Kaufman et al. [S16].
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Literal

from adsb_trust import __version__
from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import MANIFEST_FILE, obs_path, read_manifest, write_recording
from adsb_trust.schema.observation import Observation
from spoof_suite.injector import speed_gate
from spoof_suite.injector.attacks import get_attack
from spoof_suite.injector.attacks.base import AttackContext, AttackPart
from spoof_suite.injector.specs import AttackSpec, attack_id, spec_dict, spec_sha256
from spoof_suite.labels.io import write_answer_key
from spoof_suite.labels.models import (
    AttackTruth,
    BenignEvent,
    LabelRow,
    ScenarioManifest,
    SourceRef,
    SpecRef,
    Truth,
)
from spoof_suite.rng import stable_hash, stream
from spoof_suite.sim.emitter import Host
from spoof_suite.sim.profile import GROUP10_CREDIT, FieldProfile, load_profile, measure
from spoof_suite.sim.synth import read_events

SCENARIO_FILE = "scenario.json"
EXPOSURE_GAP_S = 60.0


class InjectionError(ValueError):
    pass


@dataclass
class _Item:
    obs: Observation
    key: tuple[float, int]
    label: LabelRow | None  # id filled after merge


def _with(o: Observation, **kw: object) -> Observation:
    d = o.to_json_dict()
    d.update(kw)
    return Observation.from_json_dict(d)


def _exposure(obs: Sequence[Observation], labeled: set[int]) -> dict[str, float]:
    times: dict[str, list[float]] = defaultdict(list)
    for o in obs:
        if o.id not in labeled:
            times[o.icao].append(o.t)
    out = {}
    for icao, ts in sorted(times.items()):
        ts.sort()
        total = sum(b - a for a, b in zip(ts, ts[1:], strict=False) if b - a <= EXPOSURE_GAP_S)
        out[icao] = round(total, 3)
    return out


def _speed_gate(obs: Sequence[Observation], icao: str, flagged: set[int]) -> bool:
    fixes = (
        speed_gate.Fix(o.t, o.lat, o.lon, o.gs_kt, o.id in flagged)
        for o in sorted((o for o in obs if o.icao == icao), key=lambda o: (o.t, o.id))
    )
    return speed_gate.passes(fixes)


def inject(
    rec_dir: Path,
    specs: Sequence[AttackSpec],
    seed: int,
    out: Path,
    *,
    name: str | None = None,
    profile: FieldProfile | Path | None = None,
    split: str = "none",
    tags: Sequence[str] = (),
    gz: bool = False,
) -> ScenarioManifest:
    manifest = read_manifest(rec_dir)
    source = list(read_observations(obs_path(rec_dir)))
    if not source:
        raise InjectionError(f"{rec_dir}: empty recording")
    if any(o.id != i for i, o in enumerate(source)):
        raise InjectionError(f"{rec_dir}: observation ids must be 0..n-1")
    if isinstance(profile, Path):
        prof = load_profile(profile)
    else:
        prof = profile or measure(rec_dir)
    by_icao: dict[str, list[Observation]] = defaultdict(list)
    for o in source:
        by_icao[o.icao].append(o)
    host = Host(
        src=source[0].src,
        capabilities=frozenset(manifest.capabilities),
        snapshot_times=tuple(prof.snapshot_times) if prof.snapshot_times else None,
        profile=prof,
    )
    if host.snapshot_times:
        t_lo, t_hi = host.snapshot_times[0], host.snapshot_times[-1]
    else:
        t_lo, t_hi = min(o.t for o in source), max(o.t for o in source)
    used = set(by_icao)
    ids = [attack_id(s) for s in specs]
    if len(set(ids)) != len(ids):
        raise InjectionError("two specs have the same attack_id")

    parts: list[tuple[str, AttackSpec, list[AttackPart]]] = []
    for spec, aid in zip(specs, ids, strict=True):
        attack = get_attack(spec.type)
        ctx = AttackContext(
            spec, aid, source, by_icao, manifest, prof, host, stream(seed, aid), used, t_lo, t_hi
        )
        reason = attack.supported(ctx)
        if reason:
            raise InjectionError(f"{aid}: {spec.type} is not possible on {manifest.name}: {reason}")
        try:
            result = attack.apply(ctx)
        except ValueError as e:
            raise InjectionError(str(e)) from e
        if not result:
            raise InjectionError(f"{aid}: attack produced no messages")
        parts.append((aid, spec, result))

    # Apply modifications to legit items; collect injected items.
    sub_ids: list[tuple[str, AttackSpec, AttackPart]] = []
    for aid, spec, result in parts:
        for i, part in enumerate(result):
            sub_ids.append((aid if len(result) == 1 else f"{aid}.{i}", spec, part))
    modified: dict[int, tuple[Observation, LabelRow]] = {}
    injected: list[_Item] = []
    for sid, _spec, part in sub_ids:
        for m in part.modified:
            if m.src_id in modified:
                raise InjectionError(
                    f"{sid}: message {m.src_id} is already changed by another attack"
                )
            orig = source[m.src_id]
            new = _with(orig, **m.values)
            changed = sorted(k for k in m.values if getattr(orig, k) != m.values[k])
            if not changed:
                continue
            row = LabelRow(
                id=0,
                attack_id=sid,
                action="modified",
                changed=changed,
                orig={k: getattr(orig, k) for k in changed},
                src_id=m.src_id,
                offset=m.offset,
            )
            modified[m.src_id] = (new, row)
        for n, inj in enumerate(part.injected):
            key = (inj.obs.t, stable_hash(f"{seed}:{sid}:{n}"))
            row = LabelRow(
                id=0,
                attack_id=sid,
                action="injected",
                stream="spoof" if inj.stream == "spoof" else None,
                offset=inj.offset,
            )
            injected.append(_Item(inj.obs, key, row))
    injected.sort(key=lambda it: it.key)

    # Merge: legit order is kept; injected items go in by (t, seeded hash).
    merged: list[_Item] = []
    j = 0
    for o in source:
        key = (o.t, stable_hash(f"{seed}:src:{o.id}"))
        while j < len(injected) and injected[j].key < key:
            merged.append(injected[j])
            j += 1
        if o.id in modified:
            new, row = modified[o.id]
            merged.append(_Item(new, key, row))
        else:
            merged.append(_Item(o, key, None))
    merged.extend(injected[j:])

    final: list[Observation] = []
    labels: list[LabelRow] = []
    for new_id, it in enumerate(merged):
        final.append(_with(it.obs, id=new_id))
        if it.label is not None:
            labels.append(it.label.model_copy(update={"id": new_id}))

    flagged_by: dict[str, set[int]] = defaultdict(set)
    for r in labels:
        flagged_by[r.attack_id].add(r.id)
    attacks = []
    for sid, spec, part in sub_ids:
        flagged = flagged_by.get(sid, set())
        if not flagged:
            continue
        attacks.append(
            AttackTruth(
                attack_id=sid,
                type=spec.type,
                tier=spec.tier,
                icao=part.icao,
                target_icao=part.target_icao,
                t_onset=part.t_onset,
                t_end=part.t_end,
                magnitude=part.magnitude,
                rf_model=spec.resolved_rf().kind,
                params={**spec_dict(spec), **part.extra},
                cite=spec.cite,
                n_messages=len(flagged),
                passes_speed_gate=_speed_gate(final, part.icao, flagged),
            )
        )
    scen_name = name or out.name
    events: list[BenignEvent] = read_events(rec_dir)
    labeled_ids = {r.id for r in labels}
    truth = Truth(
        scenario=scen_name,
        attacks=attacks,
        benign_events=events,
        exposure=_exposure(final, labeled_ids),
    )

    rm = write_recording(
        out,
        final,
        name=scen_name,
        source=manifest.source,
        converter_name="inject",
        converter_options={"seed": seed, "attacks": len(attacks), "base": manifest.name},
        pymodes_version=manifest.converter.pymodes_version,
        receiver=manifest.receiver,
        synthetic=manifest.synthetic,
        time=manifest.time,
        capabilities=set(manifest.capabilities),
        gz=gz,
    )
    truth_hashes = write_answer_key(out, labels, truth)
    manifest_bytes = (rec_dir / MANIFEST_FILE).read_bytes()
    credit = prof.credit or (GROUP10_CREDIT if manifest.source.format == "hesperus-json" else None)
    kind: Literal["attack", "clean", "hard_negative"] = (
        "attack" if attacks else ("hard_negative" if events else "clean")
    )
    scenario = ScenarioManifest(
        name=scen_name,
        source=SourceRef(
            recording=manifest.name,
            obs_sha256=manifest.output.sha256,
            manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
            credit=credit,
        ),
        specs=[
            SpecRef(attack_id=aid, type=s.type, sha256=spec_sha256(s), spec=spec_dict(s))
            for aid, s in zip(ids, specs, strict=True)
        ],
        seed=seed,
        injector_version=__version__,
        versions={
            "adsb_trust": __version__,
            "numpy": pkg_version("numpy"),
            "pyModeS": pkg_version("pyModeS"),
        },
        split=split,  # type: ignore[arg-type]
        kind=kind,
        tags=sorted(tags),
        outputs={
            rm.output.file: rm.output.sha256,
            MANIFEST_FILE: hashlib.sha256((out / MANIFEST_FILE).read_bytes()).hexdigest(),
            **truth_hashes,
        },
        counts={
            "observations": len(final),
            "injected": sum(1 for r in labels if r.action == "injected"),
            "modified": sum(1 for r in labels if r.action == "modified"),
            "attacks": len(attacks),
            "benign_events": len(events),
        },
    )
    import json

    (out / SCENARIO_FILE).write_text(
        json.dumps(scenario.model_dump(mode="json"), indent=2, sort_keys=True) + "\n", "utf-8"
    )
    return scenario


def read_scenario(scenario_dir: Path) -> ScenarioManifest:
    return ScenarioManifest.model_validate_json((scenario_dir / SCENARIO_FILE).read_text("utf-8"))
