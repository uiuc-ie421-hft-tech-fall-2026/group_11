"""How precisely does a decoder stamp messages? Measured on synthetic IQ with known burst times.

A fixed delay does not matter for calibration (it looks like a clock offset and is solved for), so
the result is the scatter around the average, plus the average itself: if that changes with signal
strength, a strong aircraft and a weak one get different errors, which does matter.

Sources:
    The measured decoder is readsb (wiedehopf, GPL-3.0, https://github.com/wiedehopf/readsb,
    commit 5a43f40). Its ``demod_2400.c`` stamps the end of message bit 56 on a 12 MHz count,
    choosing the best of five positions within a 2.4 MS/s sample. Bursts: ``iq/synth.py``.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from adsb_trust.calib.geo import Vec
from adsb_trust.wire.beast import BeastFrame

WINDOW_S = 1e-3


@dataclass(frozen=True)
class TimingResult:
    sent: int
    errors_s: Vec  # decoder time minus true burst start, one per decoded message

    @property
    def delay_s(self) -> float:
        return float(np.median(self.errors_s))

    @property
    def scatter_s(self) -> float:
        return float(np.std(self.errors_s))


def timing_errors(truth: Path, frames: list[BeastFrame], clock_hz: float = 12e6) -> TimingResult:
    """Compare a decoder's frames with ``truth.jsonl``. Both count from the first IQ sample."""
    sent: dict[bytes, list[float]] = defaultdict(list)
    count = 0
    for line in truth.read_text("utf-8").splitlines():
        row = json.loads(line)
        sent[bytes.fromhex(row["hex"])].append(row["t"])
        count += 1
    errors = []
    for f in frames:
        times = np.array(sent.get(f.payload, []))
        if f.is_heartbeat or not len(times):
            continue
        late = f.mlat / clock_hz - times
        best = late[np.argmin(np.abs(late))]
        if abs(best) < WINDOW_S:
            errors.append(best)
    if not errors:
        raise ValueError("no decoded message matches the truth file")
    return TimingResult(count, np.array(errors))
