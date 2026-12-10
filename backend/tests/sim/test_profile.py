from pathlib import Path

import numpy as np
from _support import PROFILE, REPO

from adsb_trust.sim.profile import (
    GROUP10_CREDIT,
    callsign_shape,
    measure,
    profile_json,
    snapshot_times_from_method,
)

FIX = REPO / "fixtures" / "recordings" / "hesperus_testtxt"


def test_measure_matches_committed_and_is_deterministic() -> None:
    a = profile_json(measure(FIX))
    assert a == profile_json(measure(FIX))
    assert a == PROFILE.read_text()


def test_profile_facts(profile) -> None:  # type: ignore[no-untyped-def]
    assert profile.credit == GROUP10_CREDIT and "Group 10" in profile.credit
    assert profile.src == "ajson"
    assert profile.rssi_fit is None  # receiver unknown for test.txt
    assert profile.rates_hz is None  # no real timestamps
    assert profile.snapshot_times == [0.0, 2.1, 3.1, 4.1, 5.1, 6.1, 7.1, 8.1]
    rssi = sorted(float(c.value) for c in profile.rssi)
    assert rssi[0] == -36.1 and rssi[-1] == -7.0
    assert {c.value for c in profile.icao_prefixes} >= {"a0", "a1"}
    assert profile.decimals["lat"] == 6


def test_sampling_follows_counts(profile) -> None:  # type: ignore[no-untyped-def]
    rng = np.random.default_rng(0)
    draws = [profile.sample_identity(rng) for _ in range(4000)]
    top = max(profile.joint, key=lambda j: j.count)
    share = sum(d == top.identity for d in draws) / len(draws)
    expected = top.count / sum(j.count for j in profile.joint)
    assert abs(share - expected) < 0.03
    seen = {c.value for c in profile.presence["position"]}
    for _ in range(50):
        p = profile.sample_presence("position", rng)
        assert p is not None and ",".join(sorted(p)) in seen
    assert profile.sample_presence("nope", rng) is None


def test_helpers(tmp_path: Path) -> None:
    assert callsign_shape("AAL1234") == "AAA9999"
    assert callsign_shape("N123AB") == "A999AA"
    assert snapshot_times_from_method("gaps_s=2.1,1", None) == [0.0, 2.1, 3.1]
    assert snapshot_times_from_method("other", 2.5) == [0.0, 1.0, 2.0]
    assert snapshot_times_from_method("other", None) is None
