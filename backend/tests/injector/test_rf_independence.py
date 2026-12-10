"""Attacker RSSI must depend on the transmitter site, not on the claimed position."""

import math
from pathlib import Path

import numpy as np

from adsb_trust.geo import haversine_m
from adsb_trust.injector.engine import inject
from adsb_trust.injector.specs import parse_spec
from adsb_trust.labels import read_answer_key
from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import read_manifest


def _spearman(x: list[float], y: list[float]) -> float:
    rx = np.argsort(np.argsort(x))
    ry = np.argsort(np.argsort(y))
    return float(np.corrcoef(rx, ry)[0, 1])


def _specs(tier: str) -> list:  # type: ignore[type-arg]
    c = {"cite": {"sources": ["S2"]}, "tier": tier}
    return [
        parse_spec({"type": "ghost", "count": 6, **c}),
        parse_spec({"type": "path_shift", "offset_km": 5, **c}),
        parse_spec({"type": "replay", "mode": "new_icao", "delay_s": 200, "segment_s": 90, **c}),
        parse_spec({"type": "dup_icao", "separation_km": 40, **c}),
        parse_spec({"type": "drift", "field": "position", "rate": 30, **c}),
    ]


def _corr(tmp: Path, rec: Path, tier: str) -> tuple[float, float]:
    inject(rec, _specs(tier), 8, tmp)
    r = read_manifest(rec).receiver
    labels, _ = read_answer_key(tmp)
    spoof = {x.id for x in labels}
    inj_x, inj_y, ben_x, ben_y = [], [], [], []
    for o in read_observations(tmp / "obs.jsonl"):
        if o.lat is None or o.rssi_dbfs is None:
            continue
        d = math.log10(max(1.0, haversine_m(r.lat, r.lon, o.lat, o.lon)))  # type: ignore[arg-type]
        (inj_x if o.id in spoof else ben_x).append(d)
        (inj_y if o.id in spoof else ben_y).append(o.rssi_dbfs)
    return _spearman(inj_x, inj_y), _spearman(ben_x[:20000], ben_y[:20000])


def test_attacker_site_is_independent(tmp_path: Path, synth_rec: Path) -> None:
    inj, ben = _corr(tmp_path / "t2", synth_rec, "T2")
    assert abs(inj) < 0.2 and ben < -0.8


def test_t3_fakes_distance_consistent_rssi(tmp_path: Path, synth_rec: Path) -> None:
    """At T3 the attacker matches the benign RSSI-vs-range law (residuals look benign)."""
    from adsb_trust.sim.profile import measure
    from adsb_trust.sim.rf import PathLoss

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
