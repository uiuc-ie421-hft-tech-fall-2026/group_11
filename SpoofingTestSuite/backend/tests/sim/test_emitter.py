import statistics

import numpy as np

from adsb_trust.schema.capability import Capability
from adsb_trust.schema.observation import validate
from spoof_suite.sim.cpr import quantize
from spoof_suite.sim.emitter import EmitOptions, Host, Ident, emit, reception_prob
from spoof_suite.sim.synth import SYNTH_CAPABILITIES
from spoof_suite.sim.trajectory import Leg, Trajectory

REC = (41.62, -87.99)


def _traj() -> Trajectory:
    return Trajectory(
        t0=0.0, lat=41.7, lon=-88.2, alt_ft=20000, gs_kt=300, track_deg=45, legs=[Leg(700)]
    )


def _ident(profile) -> Ident:  # type: ignore[no-untyped-def]
    return Ident("AAL123", profile.sample_identity(np.random.default_rng(0)))


def _emit(profile, host: Host, **kw) -> list:  # type: ignore[no-untyped-def]
    return emit(
        _traj(),
        icao="a12345",
        ident=_ident(profile),
        host=host,
        receiver=REC,
        rssi_fn=lambda s, r: -20.0,
        rng=np.random.default_rng(5),
        t_start=0,
        t_end=600,
        **kw,
    )


def test_per_message_rates_and_quantization(profile) -> None:  # type: ignore[no-untyped-def]
    host = Host(src="sim", capabilities=SYNTH_CAPABILITIES, profile=profile)
    out = _emit(profile, host)
    for o in out:
        validate(o)
    by = {k: [o for o in out if o.kind == k] for k in ("position", "velocity", "ident", "status")}
    assert 1.6 < len(by["position"]) / 600 < 2.1
    assert 0.15 < len(by["ident"]) / 600 < 0.21
    assert 0.3 < len(by["status"]) / 600 < 0.42
    gaps = [b.t - a.t for a, b in zip(by["position"], by["position"][1:], strict=False)]
    assert statistics.pstdev(gaps) / statistics.mean(gaps) > 0.05
    for o in by["position"]:
        assert o.alt_baro_ft % 25 == 0
        assert any(
            abs(q[0] - o.lat) < 1e-6 and abs(q[1] - o.lon) < 1e-6
            for q in (quantize(o.lat, o.lon, 0), quantize(o.lat, o.lon, 1))
        )
    assert all(o.vrate_fpm % 64 == 0 for o in by["velocity"])
    assert out == _emit(profile, host)


def test_sbs_host_has_no_rssi_or_integrity(profile) -> None:  # type: ignore[no-untyped-def]
    caps = frozenset({Capability.POSITION, Capability.VELOCITY, Capability.IDENTITY})
    out = _emit(profile, Host(src="sbs", capabilities=caps))
    assert out and all(o.rssi_dbfs is None and o.nic is None and o.nac_p is None for o in out)


def test_ajson_host_snapshots(profile) -> None:  # type: ignore[no-untyped-def]
    host = Host(
        src="ajson",
        capabilities=frozenset(profile.capabilities),
        snapshot_times=tuple(float(t) for t in range(0, 600, 1)),
        profile=profile,
    )
    out = _emit(profile, host)
    kinds = {o.kind for o in out}
    assert kinds == {"position", "snapshot"}
    allowed = {c.value for c in profile.presence["position"]}
    for o in out:
        if o.kind == "position":
            fields = sorted(set(o.to_json_dict()) - {"v", "id", "t", "src", "icao", "kind"})
            assert ",".join(fields) in allowed or {"lat", "lon"} <= set(fields)


def test_dropouts_and_dips(profile) -> None:  # type: ignore[no-untyped-def]
    host = Host(src="sim", capabilities=SYNTH_CAPABILITIES, profile=profile)
    opt = EmitOptions(dropouts=[(100, 150)], integrity_dips=[(200, 300, 2, 3)])
    out = _emit(profile, host, options=opt)
    assert not [o for o in out if 100 <= o.t <= 150]
    assert opt.dropout_removed > 100
    dip = [o for o in out if o.kind == "position" and 200 <= o.t <= 300]
    assert dip and all(o.nic == 2 for o in dip)


def test_reception_falls_with_range() -> None:
    opt = EmitOptions()
    assert (
        reception_prob(50_000, opt)
        > 0.9
        > reception_prob(400_000, opt)
        > reception_prob(600_000, opt)
    )
    assert reception_prob(None, opt) == opt.base_prob
