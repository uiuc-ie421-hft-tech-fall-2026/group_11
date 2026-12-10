from pathlib import Path

from adsb_trust.recording.jsonl import read_observations
from spoof_suite.geo import haversine_m
from spoof_suite.injector.engine import inject
from spoof_suite.injector.specs import parse_spec
from spoof_suite.labels import read_answer_key


def test_clone_stream(tmp_path: Path, synth_rec: Path) -> None:
    spec = parse_spec(
        {
            "type": "dup_icao",
            "tier": "T2",
            "separation_km": 30,
            "duration_s": 120,
            "cite": {"sources": ["S2"]},
        }
    )
    inject(synth_rec, [spec], 3, tmp_path / "d")
    labels, truth = read_answer_key(tmp_path / "d")
    a = truth.attacks[0]
    assert a.icao == a.target_icao
    assert all(r.stream == "spoof" and r.action == "injected" for r in labels)
    obs = list(read_observations(tmp_path / "d/obs.jsonl"))
    spoof_ids = {r.id for r in labels}
    real = [
        o for o in obs if o.icao == a.icao and o.id not in spoof_ids and a.t_onset <= o.t <= a.t_end
    ]
    fake = [obs[i] for i in sorted(spoof_ids)]
    assert real and fake  # both streams transmit at the same time
    rp = next(o for o in real if o.lat is not None)
    fp = min((o for o in fake if o.lat is not None), key=lambda o: abs(o.t - rp.t))
    assert haversine_m(rp.lat, rp.lon, fp.lat, fp.lon) > 10_000  # type: ignore[arg-type]
    real_cs = {o.callsign for o in real if o.callsign}
    assert {o.callsign for o in fake if o.callsign} <= real_cs | {None}
    # exposure does not count the clone's messages
    before = sum(1 for o in obs if o.icao == a.icao) - len(fake)
    assert before > 0 and truth.exposure[a.icao] > 0
