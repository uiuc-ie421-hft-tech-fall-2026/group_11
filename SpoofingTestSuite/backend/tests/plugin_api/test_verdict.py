import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from adsb_trust.recording.jsonl import read_observations
from spoof_suite.plugin_api import (
    API_VERSION,
    Capability,
    ContractError,
    DetectorMeta,
    IcaoTrackView,
    Observation,
    Reason,
    RunContext,
    Verdict,
    validate_meta,
    validate_verdict,
)

META = DetectorMeta(
    name="x",
    version="1.0.0",
    requires=frozenset({Capability.POSITION}),
    reason_codes={"JUMP": "Position jump"},
)


def verdict(**kw: object) -> Verdict:
    base: dict[str, object] = dict(
        detector="x",
        icao="a6d88b",
        track_id="a6d88b",
        t=1.0,
        obs_id=3,
        score=0.2,
        status="ok",
        reasons=(Reason(code="JUMP", severity=0.8, message="m", evidence={"distance_km": 38.0}),),
    )
    base.update(kw)
    return Verdict(**base)  # type: ignore[arg-type]


def test_valid_verdict() -> None:
    validate_verdict(verdict(), META)
    for status in ("warming", "na", "error"):
        validate_verdict(verdict(status=status, score=None, reasons=()), META)


@pytest.mark.parametrize(
    "kw",
    [
        {"score": 1.2},
        {"score": -0.1},
        {"score": math.nan},
        {"score": None},
        {"status": "na"},
        {"status": "maybe"},
        {"detector": "other"},
        {"t": math.inf},
        {"reasons": (Reason(code="UNDECLARED", severity=0.5, message="m"),)},
        {"reasons": (Reason(code="JUMP", severity=1.5, message="m"),)},
        {"reasons": (Reason(code="JUMP", severity=0.5, message=""),)},
        {"reasons": (Reason(code="JUMP", severity=0.5, message="m", evidence={"a": [1]}),)},
        {"reasons": (Reason(code="JUMP", severity=0.5, message="m", evidence={"a": math.nan}),)},
    ],
)
def test_invalid_verdicts(kw: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        validate_verdict(verdict(**kw), META)


@pytest.mark.parametrize(
    "kw",
    [
        {"name": ""},
        {"name": "Bad Name"},
        {"api_version": "2.0.0"},
        {"reason_codes": {"lower": "x"}},
        {"default_threshold": 1.5},
    ],
)
def test_invalid_meta(kw: dict[str, object]) -> None:
    with pytest.raises(ContractError):
        validate_meta(dataclasses.replace(META, **kw))  # type: ignore[arg-type]


def test_meta_ok_and_api_minor_compatible() -> None:
    validate_meta(META)
    major = API_VERSION.split(".")[0]
    validate_meta(dataclasses.replace(META, api_version=f"{major}.9.0"))


def test_run_context_has_no_clock_or_labels() -> None:
    ctx = RunContext.create(seed=1, capabilities=frozenset())
    names = {f.name for f in dataclasses.fields(ctx)}
    assert names == {"receiver", "capabilities", "rng", "params"}
    assert isinstance(ctx.rng, np.random.Generator)
    a = RunContext.create(seed=7, capabilities=frozenset()).rng.random(3)
    b = RunContext.create(seed=7, capabilities=frozenset()).rng.random(3)
    assert (a == b).all()


def test_track_view(main_fixtures_dir: Path) -> None:
    rec = main_fixtures_dir / "recordings/hesperus_testtxt/obs.jsonl"
    obs = [o for o in read_observations(rec) if o.icao == "aa477b"]
    tv = IcaoTrackView("aa477b", history=3)
    for o in obs:
        tv.ingest(o)
    assert tv.track_id == tv.icao == "aa477b"
    assert tv.latest("callsign") is not None and tv.latest("callsign").value == "RPA3455"  # type: ignore[union-attr]
    assert tv.latest("nope") is None
    pos = tv.positions()
    assert 0 < len(pos) <= 3
    assert [p.t for p in pos] == sorted(p.t for p in pos)


def test_track_view_ignores_unknown_fields() -> None:
    tv = IcaoTrackView("a6d88b")
    tv.ingest(Observation(v=1, id=0, t=0.0, src="sbs", icao="a6d88b", kind="other"))
    assert tv.latest("lat") is None and tv.positions() == ()
