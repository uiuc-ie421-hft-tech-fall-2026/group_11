from pathlib import Path

import pytest

from adsb_trust.recording.jsonl import read_observations
from adsb_trust.recording.writer import obs_path, read_manifest, write_recording
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.manifest import ReceiverInfo, SourceInfo, TimeInfo
from adsb_trust.schema.observation import Observation, ObservationError


def make_obs() -> list[Observation]:
    return [
        Observation(
            v=1,
            id=0,
            t=1.0,
            src="sbs",
            icao="a6d88b",
            kind="position",
            lat=41.9,
            lon=-87.9,
            alt_baro_ft=5100,
        ),
        Observation(v=1, id=1, t=0.5, src="sbs", icao="aa477b", kind="velocity", gs_kt=198.1),
        Observation(v=1, id=2, t=2.0, src="sbs", icao="a6d88b", kind="ident", callsign="RPA1"),
    ]


def write(out: Path, obs: list[Observation], gz: bool = False) -> None:
    write_recording(
        out,
        obs,
        name="t",
        source=SourceInfo(format="sbs", file="x.sbs", sha256="0" * 64, size_bytes=1),
        converter_name="sbs",
        converter_options={"tz": "UTC"},
        pymodes_version=None,
        receiver=ReceiverInfo(),
        synthetic=True,
        time=TimeInfo(kind="absolute", synthetic_time=False, method="test"),
        capabilities={Capability.POSITION, Capability.TIMESTAMPS},
        gz=gz,
    )


@pytest.mark.parametrize("gz", [False, True])
def test_round_trip_and_byte_identical(tmp_path: Path, gz: bool) -> None:
    write(tmp_path / "a", make_obs(), gz)
    write(tmp_path / "b", make_obs(), gz)
    name = "obs.jsonl.gz" if gz else "obs.jsonl"
    for f in (name, "manifest.json"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()
    assert list(read_observations(obs_path(tmp_path / "a"))) == make_obs()


def test_manifest_counts(tmp_path: Path) -> None:
    write(tmp_path, make_obs())
    m = read_manifest(tmp_path)
    assert m.counts.observations == 3
    assert m.counts.aircraft == 2
    assert m.counts.positions == 1
    assert m.counts.by_kind == {"ident": 1, "position": 1, "velocity": 1}
    assert m.counts.t_backwards == 1
    assert (m.t_min, m.t_max) == (0.5, 2.0)
    assert m.capabilities == [Capability.POSITION, Capability.TIMESTAMPS]
    import hashlib

    assert m.output.sha256 == hashlib.sha256((tmp_path / "obs.jsonl").read_bytes()).hexdigest()


def test_ids_must_be_sequential(tmp_path: Path) -> None:
    obs = make_obs()
    with pytest.raises(ValueError, match="ids"):
        write(tmp_path, [obs[1], obs[0]])


def test_reader_reports_line_number(tmp_path: Path) -> None:
    p = tmp_path / "obs.jsonl"
    p.write_text(
        '{"v":1,"id":0,"t":0,"src":"sbs","icao":"a6d88b","kind":"other"}\n'
        '{"v":1,"id":1,"t":0,"src":"sbs","icao":"BAD","kind":"other"}\n'
    )
    with pytest.raises(ObservationError, match=":2:"):
        list(read_observations(p))


def test_reader_rejects_wrong_version(tmp_path: Path) -> None:
    p = tmp_path / "obs.jsonl"
    p.write_text('{"v":9,"id":0,"t":0,"src":"sbs","icao":"a6d88b","kind":"other"}\n')
    with pytest.raises(ObservationError, match="version"):
        list(read_observations(p))
