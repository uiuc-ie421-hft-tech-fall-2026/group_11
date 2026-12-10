"""Attacker RSSI must depend on the transmitter site, not on the claimed position."""

import math
from pathlib import Path

import numpy as np

from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import read_manifest
from spoof_suite.geo import haversine_m
from spoof_suite.injector.engine import inject
from spoof_suite.injector.specs import parse_spec
from spoof_suite.labels import read_answer_key


def _specs(tier: str) -> list:  # type: ignore[type-arg]
    c = {"cite": {"sources": ["S2"]}, "tier": tier}
    return [
        parse_spec({"type": "ghost", "count": 6, **c}),
        parse_spec({"type": "path_shift", "offset_km": 5, **c}),
        parse_spec({"type": "replay", "mode": "new_icao", "delay_s": 200, "segment_s": 90, **c}),
        parse_spec({"type": "dup_icao", "separation_km": 40, **c}),
        parse_spec({"type": "drift", "field": "position", "rate": 30, **c}),
    ]


def _within(tmp: Path, rec: Path, tier: str) -> tuple[float, float]:
    """Pooled within-aircraft correlation of RSSI with log range (injected, benign)."""
    inject(rec, _specs(tier), 8, tmp)
    r = read_manifest(rec).receiver
    spoof = {x.id for x in read_answer_key(tmp)[0]}
    groups: dict[tuple[str, bool], list[tuple[float, float]]] = {}
    for o in read_observations(tmp / "obs.jsonl"):
        if o.lat is None or o.rssi_dbfs is None or o.rssi_dbfs <= -49.5 or o.rssi_dbfs >= -0.5:
            continue
        d = math.log10(max(1.0, haversine_m(r.lat, r.lon, o.lat, o.lon)))  # type: ignore[arg-type]
        groups.setdefault((o.icao, o.id in spoof), []).append((d, o.rssi_dbfs))
    out = []
    for flag in (True, False):
        xs, ys = [], []
        for (_, f), pts in groups.items():
            if f != flag or len(pts) < 10:
                continue
            mx = sum(p[0] for p in pts) / len(pts)
            my = sum(p[1] for p in pts) / len(pts)
            xs += [p[0] - mx for p in pts]
            ys += [p[1] - my for p in pts]
        out.append(float(np.corrcoef(xs, ys)[0, 1]))
    return out[0], out[1]


def test_attacker_site_is_independent(tmp_path: Path, synth_rec: Path) -> None:
    inj, ben = _within(tmp_path / "t2", synth_rec, "T2")
    assert abs(inj) < 0.2 and ben < -0.3


def test_t3_fakes_distance_consistent_rssi(tmp_path: Path, synth_rec: Path) -> None:
    """At T3 the attacker matches the benign RSSI-vs-range law (residuals look benign)."""
    from spoof_suite.sim.profile import measure
    from spoof_suite.sim.rf import PathLoss

    fit = measure(synth_rec).rssi_fit
    assert fit is not None
    law = PathLoss(fit.p0_dbfs, fit.n, fit.sigma_db)
    inject(synth_rec, _specs("T3"), 8, tmp_path / "t3")
    r = read_manifest(synth_rec).receiver
    spoof = {x.id for x in read_answer_key(tmp_path / "t3")[0]}
    resid = [
        o.rssi_dbfs - law.mean(haversine_m(r.lat, r.lon, o.lat, o.lon))  # type: ignore[arg-type,operator]
        for o in read_observations(tmp_path / "t3" / "obs.jsonl")
        if o.id in spoof and o.lat is not None and o.rssi_dbfs is not None and o.rssi_dbfs > -49
    ]
    assert len(resid) > 100
    assert abs(float(np.mean(resid))) < 1.0 and float(np.std(resid)) < 2.5
