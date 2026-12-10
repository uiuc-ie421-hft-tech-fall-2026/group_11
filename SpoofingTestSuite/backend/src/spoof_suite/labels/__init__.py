"""The answer key: what the injector added or changed. Never visible to detectors.

Sources:
    .planning/research/ARCHITECTURE.md, Pillar 2 (sidecar labels, two granularities);
    .planning/research/PITFALLS.md, Pitfalls 2 and 3 (labels must not reach detectors);
    Kaufman, Rosset, Perlich, "Leakage in Data Mining", KDD 2011 [S16].
"""

from spoof_suite.labels.io import read_answer_key, write_answer_key
from spoof_suite.labels.models import (
    AttackTruth,
    BenignEvent,
    Cite,
    LabelRow,
    Magnitude,
    ScenarioManifest,
    Truth,
    check_consistency,
)

__all__ = [
    "AttackTruth",
    "BenignEvent",
    "Cite",
    "LabelRow",
    "Magnitude",
    "ScenarioManifest",
    "Truth",
    "check_consistency",
    "read_answer_key",
    "write_answer_key",
]
