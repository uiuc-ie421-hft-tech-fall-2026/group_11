"""Deterministic reading and writing of truth/labels.jsonl and truth/truth.json.

Sources:
    Reuses Phase 1's deterministic JSONL writer (recording/jsonl.py); format per
    02-CONTEXT.md D-42..D-44.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

from adsb_trust.recording.jsonl import encode_lines, read_jsonl
from spoof_suite.labels.models import LabelRow, Truth, check_consistency

TRUTH_DIR = "truth"
LABELS_FILE = "labels.jsonl"
TRUTH_FILE = "truth.json"


def truth_json(truth: Truth) -> str:
    return json.dumps(truth.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def write_answer_key(
    scenario_dir: Path, labels: Sequence[LabelRow], truth: Truth
) -> dict[str, str]:
    """Write truth/ and return sha256 of each file, keyed by relative path."""
    check_consistency(truth, list(labels))
    out = scenario_dir / TRUTH_DIR
    out.mkdir(parents=True, exist_ok=True)
    label_bytes = encode_lines(
        (r.model_dump(mode="json", exclude_none=True) for r in labels), gz=False
    )
    truth_bytes = truth_json(truth).encode("utf-8")
    (out / LABELS_FILE).write_bytes(label_bytes)
    (out / TRUTH_FILE).write_bytes(truth_bytes)
    return {
        f"{TRUTH_DIR}/{LABELS_FILE}": hashlib.sha256(label_bytes).hexdigest(),
        f"{TRUTH_DIR}/{TRUTH_FILE}": hashlib.sha256(truth_bytes).hexdigest(),
    }


def read_answer_key(scenario_dir: Path) -> tuple[list[LabelRow], Truth]:
    d = scenario_dir / TRUTH_DIR
    labels = [LabelRow.model_validate(x) for x in read_jsonl(d / LABELS_FILE)]
    truth = Truth.model_validate_json((d / TRUTH_FILE).read_text("utf-8"))
    check_consistency(truth, labels)
    return labels, truth
