"""Leakage probe: can a plain classifier tell injected messages from real ones by artifacts
alone (field presence, number formatting, message mix, timing), without any physics?

If it can, a detector could score well by spotting how our injector writes data instead
of how spoofs behave, and every result on the suite would be inflated. The probe groups
messages by (scenario, ICAO, message kind, injected or not), cuts each group into chunks of
20 consecutive messages (so injected and real samples have the same size), turns each
chunk into artifact features,
trains a gradient-boosted classifier with group-wise cross-validation (folds split by
scenario), and reports AUROC per attack type. The gate: every cell must stay at or below
0.60. A positive control (a deliberately leaky copy of the ghost scenarios: positions
rounded to 2 decimals, times to whole seconds) must score at least 0.90, which shows the
probe can see leaks when they exist.

Timing features (message rate, gaps) are used only for ghost and replay, where the injector
sets the timing. Modified messages (path shift, drift) keep the real aircraft's timing,
field presence and message mix, so only the formatting of the values the injector wrote
is tested for them. A doubled message rate is the duplicate-ICAO attack itself rather than
an artifact.

Sources:
    Leakage in benchmark design: Kaufman et al., "Leakage in data mining" [S16]. Gradient
    boosting, GroupKFold and AUROC: scikit-learn [S15]. AUROC as a measure: Fawcett, "An
    introduction to ROC analysis" [S22]. 02-CONTEXT.md D-52, D-53.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import obs_path
from adsb_trust.schema.observation import Observation
from spoof_suite.labels.io import read_answer_key

GATE = 0.60
CONTROL_MIN = 0.90
MIN_POSITIVE_GROUPS = 5
CHUNK = 20
NEG_PER_POS = 20
REPEATS = 3
# Timing features are only meaningful where the injector chose the timing. Modified
# messages (path_shift, drift) keep the real aircraft's timing, so a timing signal there
# would only show which aircraft was picked; a doubled rate is the dup_icao attack itself.
TIMING_TYPES = frozenset({"ghost", "replay"})
# Attacks that change values inside real messages: the injector writes only those values,
# so only their formatting can leak. Presence and message mix are the real aircraft's.
MODIFIED_TYPES = frozenset({"path_shift", "drift"})

FIELD_NAMES = (
    "lat",
    "lon",
    "alt_baro_ft",
    "alt_geom_ft",
    "gs_kt",
    "track_deg",
    "vrate_fpm",
    "callsign",
    "squawk",
    "category",
    "rssi_dbfs",
    "nic",
    "nac_p",
    "nac_v",
    "sil",
    "version",
    "on_ground",
)
DECIMAL_NAMES = ("t", "lat", "lon", "gs_kt", "track_deg", "rssi_dbfs")
_DEC = slice(len(FIELD_NAMES), len(FIELD_NAMES) + len(DECIMAL_NAMES))
KINDS = ("position", "velocity", "ident", "status", "snapshot", "other")

Transform = Callable[[Observation, bool], Observation]


def _decimals(x: float) -> int:
    s = repr(float(x))
    if "e" in s or "E" in s:
        return 10
    return len(s.split(".")[1].rstrip("0")) if "." in s else 0


@dataclass
class GroupRow:
    scenario: str
    icao: str
    kind: str
    positive: bool
    attack_type: str | None
    fields: list[float]
    timing: list[float]


@dataclass
class ProbeReport:
    cells: dict[str, dict[str, Any]] = field(default_factory=dict)
    control: float | None = None
    passed: bool = True

    def to_json(self) -> str:
        return (
            json.dumps(
                {
                    "gate": GATE,
                    "control_min": CONTROL_MIN,
                    "cells": self.cells,
                    "control": self.control,
                    "passed": self.passed,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        )


def _features(msgs: Sequence[Observation]) -> tuple[list[float], list[float]]:
    n = len(msgs)
    present = [sum(getattr(o, f) is not None for o in msgs) / n for f in FIELD_NAMES]
    decs = []
    for f in DECIMAL_NAMES:
        vals = [_decimals(v) for o in msgs if (v := getattr(o, f)) is not None]
        decs.append(float(np.mean(vals)) if vals else -1.0)
    kinds = [float(str(msgs[0].kind) == k) for k in KINDS]
    frac = [o.t - np.floor(o.t) for o in msgs]
    tfrac = [float(np.mean(frac)), float(np.std(frac))]
    ts = sorted(o.t for o in msgs)
    span = ts[-1] - ts[0]
    gaps = np.diff(ts) if n > 1 else np.array([0.0])
    timing = [
        n / max(span, 1.0),
        float(np.median(gaps)),
        float(np.std(gaps) / (np.mean(gaps) + 1e-9)),
    ]
    return present + decs + kinds + tfrac, timing


def load_groups(scenario_dir: Path, transform: Transform | None = None) -> list[GroupRow]:
    labels, truth = read_answer_key(scenario_dir)
    types = {a.attack_id: a.type for a in truth.attacks}
    label_of = {r.id: types[r.attack_id] for r in labels}
    groups: dict[tuple[str, str, bool], list[Observation]] = {}
    gtype: dict[tuple[str, str, bool], str] = {}
    for o in read_observations(obs_path(scenario_dir)):
        pos = o.id in label_of
        if transform is not None:
            o = transform(o, pos)
        key = (o.icao, str(o.kind), pos)
        groups.setdefault(key, []).append(o)
        if pos:
            gtype[key] = label_of[o.id]
    rows = []
    for (icao, kind, pos), msgs in sorted(groups.items()):
        msgs.sort(key=lambda o: o.t)
        for i in range(0, len(msgs) - CHUNK + 1, CHUNK):
            f, t = _features(msgs[i : i + CHUNK])
            rows.append(
                GroupRow(scenario_dir.name, icao, kind, pos, gtype.get((icao, kind, pos)), f, t)
            )
    return rows


def _oof_scores(
    rows: Sequence[GroupRow], use_timing: bool, seed: int, written_only: bool = False
) -> np.ndarray:
    """Out-of-fold positive-class scores; folds never split a scenario."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.model_selection import GroupKFold

    x = np.array(
        [
            (r.fields[_DEC] if written_only else r.fields) + (r.timing if use_timing else [])
            for r in rows
        ],
        dtype=float,
    )
    y = np.array([r.positive for r in rows], dtype=int)
    groups = np.array([r.scenario for r in rows])
    n_splits = min(5, len(set(groups)))
    scores = np.full(len(rows), np.nan)
    if n_splits < 2 or len(set(y)) < 2:
        return scores
    for train, test in GroupKFold(n_splits=n_splits).split(x, y, groups):
        if len(set(y[train])) < 2:
            continue
        clf = HistGradientBoostingClassifier(
            max_iter=100, random_state=seed, class_weight="balanced"
        )
        clf.fit(x[train], y[train])
        scores[test] = clf.predict_proba(x[test])[:, 1]
    return scores


def _cell_rows(rows: Sequence[GroupRow], attack_type: str, seed: int) -> list[GroupRow]:
    """This type's positive chunks plus a seeded sample of negative chunks (at most
    NEG_PER_POS per positive), from the same scenarios' benign traffic."""
    pos = [r for r in rows if r.attack_type == attack_type]
    neg = [r for r in rows if not r.positive]
    cap = max(len(pos) * NEG_PER_POS, 200)
    if len(neg) > cap:
        rng = np.random.default_rng(seed)
        keep = sorted(rng.choice(len(neg), size=cap, replace=False).tolist())
        neg = [neg[i] for i in keep]
    return pos + neg


def _cell_auc(rows: Sequence[GroupRow], scores: np.ndarray, attack_type: str) -> dict[str, Any]:
    from sklearn.metrics import roc_auc_score

    idx = [
        i
        for i, r in enumerate(rows)
        if (r.attack_type == attack_type or not r.positive) and not np.isnan(scores[i])
    ]
    n_pos = len({(rows[i].scenario, rows[i].icao) for i in idx if rows[i].positive})
    y = [int(rows[i].positive) for i in idx]
    if n_pos < MIN_POSITIVE_GROUPS or sum(y) in (0, len(y)):
        return {"status": "insufficient", "positive_groups": n_pos}
    auc = float(roc_auc_score(y, scores[idx]))
    return {
        "status": "pass" if auc <= GATE else "fail",
        "auroc": round(auc, 4),
        "positive_groups": n_pos,
        "positive_chunks": sum(y),
        "negative_chunks": len(y) - sum(y),
    }


def _cell(rows: Sequence[GroupRow], attack_type: str, seed: int) -> dict[str, Any]:
    """Mean AUROC over REPEATS runs (different negative samples and classifier seeds), which
    steadies the number when only a few attacked aircraft are available."""
    runs = []
    for k in range(REPEATS):
        sub = _cell_rows(rows, attack_type, seed + k)
        scores = _oof_scores(
            sub, attack_type in TIMING_TYPES, seed + k, written_only=attack_type in MODIFIED_TYPES
        )
        runs.append(_cell_auc(sub, scores, attack_type))
    if any(r["status"] == "insufficient" for r in runs):
        return runs[0]
    auc = float(np.mean([r["auroc"] for r in runs]))
    return {
        **runs[0],
        "status": "pass" if auc <= GATE else "fail",
        "auroc": round(auc, 4),
        "auroc_runs": [r["auroc"] for r in runs],
    }


def probe(rows: Sequence[GroupRow], seed: int = 0) -> dict[str, dict[str, Any]]:
    """AUROC per attack type: artifact features, plus timing for TIMING_TYPES."""
    types = sorted({r.attack_type for r in rows if r.attack_type})
    return {t: _cell(rows, t, seed) for t in types}


def leaky_control(o: Observation, positive: bool) -> Observation:
    """Positive control transform: a crude injector that rounds what it writes."""
    if not positive:
        return o
    from dataclasses import replace

    return replace(
        o,
        t=float(round(o.t)),
        lat=None if o.lat is None else round(o.lat, 2),
        lon=None if o.lon is None else round(o.lon, 2),
    )


def run_probe(scenario_dirs: Sequence[Path], seed: int = 0) -> ProbeReport:
    per_dir = {d: load_groups(d) for d in scenario_dirs}
    rows = [r for d in scenario_dirs for r in per_dir[d]]
    report = ProbeReport(cells=probe(rows, seed))
    ghost_dirs = [d for d in scenario_dirs if any(r.attack_type == "ghost" for r in per_dir[d])]
    if ghost_dirs:
        ctl_rows = [r for d in ghost_dirs for r in load_groups(d, leaky_control)]
        cell = _cell(ctl_rows, "ghost", seed)
        report.control = cell.get("auroc")
    fails = [c for c in report.cells.values() if c["status"] == "fail"]
    control_ok = not ghost_dirs or (report.control is not None and report.control >= CONTROL_MIN)
    report.passed = not fails and control_ok
    return report
