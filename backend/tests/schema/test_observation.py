import math

import pytest

from adsb_trust.schema.observation import Observation, ObservationError, validate


def obs(**kw: object) -> Observation:
    base: dict[str, object] = dict(v=1, id=0, t=0.0, src="ajson", icao="a6d88b", kind="snapshot")
    base.update(kw)
    return Observation(**base)  # type: ignore[arg-type]


def test_minimal_valid_and_optional_fields_default_to_none() -> None:
    o = obs()
    validate(o)
    assert o.lat is None and o.rssi_dbfs is None and o.raw is None


def test_json_dict_drops_unknowns_and_round_trips() -> None:
    o = obs(lat=41.9, lon=-87.9, gs_kt=250.0)
    d = o.to_json_dict()
    assert "rssi_dbfs" not in d and d["lat"] == 41.9
    assert Observation.from_json_dict(d) == o


def test_unknown_key_rejected() -> None:
    with pytest.raises(ObservationError, match="unknown field"):
        Observation.from_json_dict({**obs().to_json_dict(), "dlat": 1.0})


@pytest.mark.parametrize("icao", ["A6D88B", "a6d88", "xyz123", "a6d88b0"])
def test_bad_icao(icao: str) -> None:
    with pytest.raises(ObservationError):
        validate(obs(icao=icao))


def test_tisb_tilde_icao_ok() -> None:
    validate(obs(icao="~a6d88b"))


@pytest.mark.parametrize(
    "kw",
    [
        {"lat": 91.0, "lon": 0.0},
        {"lat": 0.0, "lon": -181.0},
        {"lat": 1.0},
        {"rssi_dbfs": 3.0},
        {"nic": 12},
        {"nac_p": -1},
        {"sil": 4},
        {"track_deg": 361.0},
        {"cpr_fmt": 2},
        {"t": math.nan},
        {"t": math.inf},
        {"v": 2},
        {"id": -1},
        {"raw": "8D40"},
    ],
)
def test_out_of_range_rejected(kw: dict[str, object]) -> None:
    with pytest.raises(ObservationError):
        validate(obs(**kw))
